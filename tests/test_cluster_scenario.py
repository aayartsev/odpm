"""Cluster scenario: pod start inside the container and image bake guards (ADR-031)."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from dev_project import constants
from dev_project.config.odoo_conf import OdooConfBuilder
from dev_project.config.state import AddonLayoutState, BootstrapState, DockerLayoutState
from dev_project.errors import ConfigError
from dev_project.image_layers.ensure import cluster_cmd_line
from dev_project.image_layers.fingerprint import compute_app_fingerprint
from dev_project.inside_docker_app import cluster_runtime, run_odoo, secret_mask
from dev_project.inside_docker_app.exceptions import (
    ClusterConfigError,
    PostgresError,
    TenantDatabaseError,
)
from dev_project.inside_docker_app.odoo_argv import replace_config_arg
from dev_project.inside_docker_app.odoo_checker import dispatch
from dev_project.inside_docker_app.odoo_checker.cluster_init import (
    prepare_tenant_database,
)
from dev_project.inside_docker_app.odoo_checker.db_ops import (
    DbCreationParams,
    OdooDbOps,
)
from dev_project.inside_docker_app.odoo_checker.db_state import (
    DbInitLock,
    DbState,
    detect_db_state,
)
from dev_project.inside_docker_app.odoo_checker.pg_params import resolve_pg_params
from dev_project.inside_docker_app.odoo_checker.runtime import apply_odoo_config
from dev_project.manifest.odoo_conf_policy import frozen_keys_for_scenario
from dev_project.manifest.reader import ManifestView
from dev_project.project_env import bake_secret_scan
from dev_project.project_env.bake_secret_scan import (
    find_secret_in_context,
    significant_secret_values,
)
from dev_project.scenario_policy import ScenarioPolicy

from tests.container_config_helpers import (
    minimal_container_config,
    minimal_container_config_dict,
)


class ClusterPolicyTests(unittest.TestCase):
    def test_cluster_builds_image_like_ci(self):
        policy = ScenarioPolicy.from_scenario(constants.CLUSTER_SCENARIO)
        self.assertTrue(policy.is_cluster())
        self.assertTrue(policy.builds_image())
        self.assertFalse(policy.mount_runtime_config_from_host())
        self.assertFalse(policy.install_debugpy)

    def test_ci_is_not_cluster(self):
        policy = ScenarioPolicy.from_scenario(constants.CI_SCENARIO)
        self.assertFalse(policy.is_cluster())
        self.assertTrue(policy.builds_image())

    def test_frozen_keys_include_db_and_listing(self):
        frozen = frozen_keys_for_scenario(constants.CLUSTER_SCENARIO)
        for key in (
            "db_host", "db_password", "list_db", "dbfilter", "db_system", "admin_passwd",
        ):
            self.assertIn(key, frozen)

    def test_baked_odoo_conf_has_cluster_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf_path = Path(tmp, constants.ODOO_CONF_NAME)
            conf_path.write_text(
                "[options]\ndb_host = db\ndb_password = odoo\nlist_db = True\n",
                encoding="utf-8",
            )
            config = MagicMock()
            config.policy = ScenarioPolicy.from_scenario(constants.CLUSTER_SCENARIO)
            config.docker_layout = DockerLayoutState(
                path_odoo_conf=str(conf_path),
                docker_dirs_with_addons=["/home/odoo/extra-addons"],
                docker_project_dir="/home/odoo",
            )
            config.addon_layout = AddonLayoutState()
            config.bootstrap = BootstrapState(
                manifest_view=ManifestView(
                    manifest_schema=2,
                    requires_odpm="4.6.0",
                    raw_normalized={},
                    odoo_conf={"options": {"workers": "4", "proxy_mode": "False"}},
                )
            )
            OdooConfBuilder(config).generate_odoo_conf_docker_data()
        options = config.docker_layout.odoo_config_data["options"]
        self.assertEqual(options["db_host"], "")
        self.assertEqual(options["db_password"], "")
        self.assertEqual(options["list_db"], "False")
        self.assertEqual(options["dbfilter"], "")
        self.assertEqual(options["http_interface"], "0.0.0.0")
        self.assertEqual(options["workers"], "4")
        self.assertEqual(options["proxy_mode"], "False")
        self.assertEqual(
            config.docker_layout.odoo_conf_manifest_keys, ["proxy_mode", "workers"]
        )


class PgParamsTests(unittest.TestCase):
    def test_conf_wins_then_env_then_default(self):
        params = resolve_pg_params(
            {"db_host": "conf-host", "db_port": "", "db_user": ""},
            {"PGHOST": "env-host", "PGPORT": "6432", "PGPASSWORD": "pw"},
        )
        self.assertEqual(params.host.value, "conf-host")
        self.assertEqual(params.host.source, "odoo.conf")
        self.assertEqual(params.port_number, 6432)
        self.assertEqual(params.port.source, "PGPORT")
        self.assertIsNone(params.user.value)
        self.assertEqual(params.user.source, "default")

    def test_defaults_without_env(self):
        params = resolve_pg_params({}, {})
        self.assertEqual(params.host.value, "localhost")
        self.assertEqual(params.port_number, 5432)

    def test_describe_hides_password(self):
        params = resolve_pg_params({}, {"PGPASSWORD": "very-secret"})
        self.assertNotIn("very-secret", params.describe())
        self.assertIn("password set (PGPASSWORD)", params.describe())

    def test_unix_socket_host(self):
        params = resolve_pg_params({}, {"PGHOST": "/var/run/postgresql"})
        self.assertTrue(params.is_unix_socket)

    def test_invalid_port_is_config_error(self):
        params = resolve_pg_params({}, {"PGPORT": "abc"})
        with self.assertRaises(ClusterConfigError) as ctx:
            _ = params.port_number
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_CLUSTER_CONFIG_INVALID)


class SecretReadingTests(unittest.TestCase):
    def test_env_value_wins(self):
        self.assertEqual(
            cluster_runtime.read_secret("X", {"X": "a", "X_FILE": "/nope"}), "a"
        )

    def test_file_value_strips_trailing_newline(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write("from-file\n")
        self.addCleanup(os.unlink, handle.name)
        self.assertEqual(
            cluster_runtime.read_secret("X", {"X_FILE": handle.name}), "from-file"
        )

    def test_unreadable_file_is_config_error(self):
        with self.assertRaises(ClusterConfigError):
            cluster_runtime.read_secret("X", {"X_FILE": "/nonexistent/secret"})

    def test_master_password_random_when_unset(self):
        first = cluster_runtime.master_password({})
        second = cluster_runtime.master_password({})
        self.assertNotEqual(first, second)
        self.assertNotEqual(first, "admin")
        self.assertEqual(
            cluster_runtime.master_password({constants.ODOO_ADMIN_PASSWD_ENV: "m"}),
            "m",
        )

    def test_admin_login_falls_back_to_baked(self):
        login, password = cluster_runtime.tenant_admin_credentials(
            {constants.ODPM_DB_ADMIN_PASSWORD_ENV: "p"}, default_login="admin"
        )
        self.assertEqual((login, password), ("admin", "p"))


class ConfigArgTests(unittest.TestCase):
    def test_replaces_short_flag(self):
        self.assertEqual(
            replace_config_arg(["bin", "-c", "/old", "-d", "x"], "/new"),
            ["bin", "-c", "/new", "-d", "x"],
        )

    def test_replaces_long_flag_with_equals(self):
        self.assertEqual(
            replace_config_arg(["bin", "--config=/old"], "/new"),
            ["bin", "--config=/new"],
        )

    def test_adds_after_odoo_bin(self):
        self.assertEqual(
            replace_config_arg(["bin", "-d", "x"], "/new"),
            ["bin", "-c", "/new", "-d", "x"],
        )


class PrepareClusterStartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf_d = os.path.join(self.tmp.name, "conf.d")
        os.makedirs(self.conf_d)
        self.runtime_dir = os.path.join(self.tmp.name, "runtime")
        self.environ = {
            constants.ODPM_ODOO_CONF_D_ENV: self.conf_d,
            constants.ODPM_RUNTIME_DIR_ENV: self.runtime_dir,
        }

    def _config(self, **overrides):
        payload = {
            "odpm_scenario": constants.CLUSTER_SCENARIO,
            "venv_mode": constants.VENV_MODE_BAKED,
            "odoo_config_data": {
                "options": {
                    "db_host": "",
                    "db_port": "",
                    "db_user": "",
                    "db_password": "",
                    "workers": "2",
                    "list_db": "True",
                }
            },
        }
        payload.update(overrides)
        return minimal_container_config(**payload)

    def test_pgdatabase_appends_database_flag(self):
        config = self._config()
        argv = cluster_runtime.prepare_cluster_start(
            config, ["bin"], {**self.environ, "PGDATABASE": "tenant1"}
        ).odoo_argv
        conf_path = os.path.join(self.runtime_dir, "odoo.conf")
        self.assertEqual(argv, ["bin", "-c", conf_path, "-d", "tenant1"])
        self.assertEqual(config.arguments, {"d": "tenant1"})
        self.assertEqual(config.docker_path_odoo_conf, conf_path)

    def test_command_database_wins_over_pgdatabase(self):
        config = self._config()
        with self.assertLogs(level="WARNING") as logs:
            argv = cluster_runtime.prepare_cluster_start(
                config, ["bin", "-d", "cmd"], {**self.environ, "PGDATABASE": "env"}
            ).odoo_argv
        self.assertEqual(argv[-2:], ["-d", "cmd"])
        self.assertEqual(config.arguments, {"d": "cmd"})
        self.assertIn("PGDATABASE (env)", "\n".join(logs.output))

    def test_missing_database_name_is_config_error(self):
        environ = {**self.environ, constants.ODPM_INSTANCE_MODE_ENV: "single"}
        with self.assertRaises(ClusterConfigError) as ctx:
            cluster_runtime.prepare_cluster_start(self._config(), ["bin"], environ)
        self.assertEqual(ctx.exception.exit_code, 14)
        self.assertIn("PGDATABASE", str(ctx.exception))

    def test_baked_operations_are_ignored(self):
        config = self._config(
            arguments={"d": "baked", "db_restore": "/x.zip", "sql_execute": True},
            run_mode=constants.RUN_MODE_BOOTSTRAP_ONLY,
        )
        with self.assertLogs(level="WARNING") as logs:
            cluster_runtime.prepare_cluster_start(
                config, ["bin"], {**self.environ, "PGDATABASE": "t"}
            )
        self.assertEqual(config.arguments, {"d": "t"})
        self.assertEqual(config.run_mode, constants.RUN_MODE_ODOO)
        self.assertIn("--db-restore", "\n".join(logs.output))

    def test_forced_options_and_empty_db_keys_dropped(self):
        config = self._config()
        cluster_runtime.prepare_cluster_start(
            config, ["bin"], {**self.environ, "PGDATABASE": "t"}
        )
        options = config.odoo_config_data["options"]
        for key in ("db_host", "db_port", "db_user", "db_password"):
            self.assertNotIn(key, options)
        self.assertEqual(options["list_db"], "False")
        self.assertEqual(options["dbfilter"], "")
        self.assertEqual(options["workers"], "2")

    def test_conf_d_overrides_in_name_order(self):
        Path(self.conf_d, "10-a.conf").write_text(
            "[options]\nworkers = 4\nlimit_time_real = 100\n", encoding="utf-8"
        )
        Path(self.conf_d, "20-b.conf").write_text(
            "[options]\nworkers = 6\n", encoding="utf-8"
        )
        Path(self.conf_d, "ignored.txt").write_text(
            "[options]\nworkers = 99\n", encoding="utf-8"
        )
        config = self._config()
        cluster_runtime.prepare_cluster_start(
            config, ["bin"], {**self.environ, "PGDATABASE": "t"}
        )
        options = config.odoo_config_data["options"]
        self.assertEqual(options["workers"], "6")
        self.assertEqual(options["limit_time_real"], "100")

    def test_conf_d_frozen_key_rejected(self):
        Path(self.conf_d, "bad.conf").write_text(
            "[options]\ndb_host = elsewhere\n", encoding="utf-8"
        )
        with self.assertRaises(ClusterConfigError) as ctx:
            cluster_runtime.prepare_cluster_start(
                self._config(), ["bin"], {**self.environ, "PGDATABASE": "t"}
            )
        self.assertIn("db_host", str(ctx.exception))

    def test_db_system_points_at_tenant_on_odoo20(self):
        config = self._config(odoo_version="20.0")
        cluster_runtime.prepare_cluster_start(
            config, ["bin"], {**self.environ, "PGDATABASE": "t"}
        )
        self.assertEqual(config.odoo_config_data["options"]["db_system"], "t")

    def test_db_system_not_set_before_odoo20(self):
        config = self._config(odoo_version="19.0")
        cluster_runtime.prepare_cluster_start(
            config, ["bin"], {**self.environ, "PGDATABASE": "t"}
        )
        self.assertNotIn("db_system", config.odoo_config_data["options"])

    def test_missing_conf_d_directory_is_fine(self):
        environ = {**self.environ, constants.ODPM_ODOO_CONF_D_ENV: "/nonexistent"}
        cluster_runtime.prepare_cluster_start(
            self._config(), ["bin"], {**environ, "PGDATABASE": "t"}
        )

    def test_masked_options_hide_secrets(self):
        masked = cluster_runtime.masked_options(
            {"admin_passwd": "x", "smtp_password": "y", "workers": "2"}
        )
        self.assertEqual(masked["admin_passwd"], "***")
        self.assertEqual(masked["smtp_password"], "***")
        self.assertEqual(masked["workers"], "2")


class ContainerImportTests(unittest.TestCase):
    def test_run_odoo_imports_without_manifest_dependencies(self):
        """The container venv has no jsonschema; the entry point must not need it."""
        code = (
            "import sys\n"
            "class _Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name == 'jsonschema' or name.startswith('jsonschema.'):\n"
            "            raise ImportError('blocked')\n"
            "        return None\n"
            "sys.meta_path.insert(0, _Block())\n"
            "import dev_project.inside_docker_app.run_odoo\n"
            "import dev_project.inside_docker_app.odoo_checker.checker\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class RunOdooClusterTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = logging.getLogRecordFactory()
        self.addCleanup(logging.setLogRecordFactory, factory)
        self.addCleanup(secret_mask.clear_secrets)

    @patch("dev_project.inside_docker_app.run_odoo.os.execv")
    @patch("dev_project.inside_docker_app.run_odoo.run_container_bootstrap")
    def test_exec_uses_runtime_conf_and_tenant(self, mock_bootstrap, mock_execv):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = os.path.join(tmp, "config.json")
            Path(config_path).write_text(
                json.dumps(
                    minimal_container_config_dict(
                        odpm_scenario=constants.CLUSTER_SCENARIO,
                        venv_mode=constants.VENV_MODE_BAKED,
                    )
                ),
                encoding="utf-8",
            )
            env = {
                constants.ODPM_CONFIG_PATH_ENV: config_path,
                constants.ODPM_RUNTIME_DIR_ENV: os.path.join(tmp, "rt"),
                constants.ODPM_ODOO_CONF_D_ENV: os.path.join(tmp, "conf.d"),
                "PGDATABASE": "tenant",
            }
            with patch.dict(os.environ, env):
                run_odoo.run_odoo(["--", "/home/odoo/odoo/odoo-bin", "-c", "/home/odoo/odoo.conf"])
        exec_argv = mock_execv.call_args[0][1]
        self.assertIn(os.path.join(tmp, "rt", "odoo.conf"), exec_argv)
        self.assertNotIn("/home/odoo/odoo.conf", exec_argv)
        self.assertEqual(exec_argv[-2:], ["-d", "tenant"])
        self.assertEqual(mock_bootstrap.call_args[0][0].arguments, {"d": "tenant"})


class _FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.queries: list[str] = []

    def execute(self, query, params=None):
        self.queries.append(query)

    def fetchone(self):
        return self.rows.pop(0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DetectDbStateTests(unittest.TestCase):
    def test_empty(self):
        state, _ = detect_db_state(_FakeCursor([(False,), (0,)]))
        self.assertIs(state, DbState.EMPTY)

    def test_ready(self):
        state, _ = detect_db_state(_FakeCursor([(True,), ("installed",)]))
        self.assertIs(state, DbState.READY)

    def test_partial_base_not_installed(self):
        state, reason = detect_db_state(_FakeCursor([(True,), ("to install",)]))
        self.assertIs(state, DbState.PARTIAL)
        self.assertIn("to install", reason)

    def test_partial_foreign_tables(self):
        state, _ = detect_db_state(_FakeCursor([(False,), (3,)]))
        self.assertIs(state, DbState.PARTIAL)


class _LockConnection:
    def __init__(self, answers):
        self.answers = list(answers)
        self.closed = False
        self.unlocked = False

    def cursor(self):
        connection = self

        class _Cursor(_FakeCursor):
            def execute(self, query, params=None):
                if "unlock" in query:
                    connection.unlocked = True
                else:
                    self.rows.append((connection.answers.pop(0),))

        return _Cursor([])

    def close(self):
        self.closed = True


class DbInitLockTests(unittest.TestCase):
    def test_waits_then_acquires(self):
        connection = _LockConnection([False, False, True])
        sleeps: list[float] = []
        lock = DbInitLock(
            connection, "t", timeout=100, sleep=sleeps.append, clock=lambda: 0.0
        )
        with lock:
            pass
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(connection.unlocked)
        self.assertTrue(connection.closed)

    def test_timeout_exit_code(self):
        connection = _LockConnection([False, False])
        ticks = iter([0.0, 0.0, 10.0])
        lock = DbInitLock(
            connection, "t", timeout=5, sleep=lambda _s: None, clock=lambda: next(ticks)
        )
        with self.assertRaises(PostgresError) as ctx:
            lock.acquire()
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_POSTGRES_UNAVAILABLE)
        self.assertTrue(connection.closed)


class PrepareTenantDatabaseTests(unittest.TestCase):
    def _run(self, states, environ=None, initialize=None):
        """*states* are the successive DbState values detect_db_state returns."""
        calls: list[tuple[str, str]] = []

        def default_initialize(login, password):
            calls.append((login, password))

        pending = list(states)
        with patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init.DbInitLock"
        ) as lock_cls, patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init._read_state",
            side_effect=lambda _c: (pending.pop(0), "test"),
        ):
            lock_cls.return_value.__enter__.return_value = None
            lock_cls.return_value.__exit__.return_value = False
            result = prepare_tenant_database(
                "tenant",
                resolve_pg_params({}, {}),
                environ=environ or {},
                default_admin_login="admin",
                initialize=initialize or default_initialize,
                connect=lambda **_kw: MagicMock(),
            )
        return result, calls

    def test_ready_skips_init(self):
        result, calls = self._run([DbState.READY])
        self.assertIs(result, DbState.READY)
        self.assertEqual(calls, [])

    def test_partial_exit_13(self):
        with self.assertRaises(TenantDatabaseError) as ctx:
            self._run([DbState.PARTIAL])
        self.assertEqual(ctx.exception.exit_code, 13)

    def test_empty_without_admin_password_exit_14(self):
        with self.assertRaises(ClusterConfigError) as ctx:
            self._run([DbState.EMPTY])
        self.assertEqual(ctx.exception.exit_code, 14)

    def test_empty_initializes_with_env_credentials(self):
        env = {
            constants.ODPM_DB_ADMIN_LOGIN_ENV: "boss",
            constants.ODPM_DB_ADMIN_PASSWORD_ENV: "pw",
        }
        result, calls = self._run([DbState.EMPTY, DbState.READY], environ=env)
        self.assertIs(result, DbState.READY)
        self.assertEqual(calls, [("boss", "pw")])

    def test_init_that_leaves_partial_exit_13(self):
        env = {constants.ODPM_DB_ADMIN_PASSWORD_ENV: "pw"}
        with self.assertRaises(TenantDatabaseError) as ctx:
            self._run([DbState.EMPTY, DbState.PARTIAL], environ=env)
        self.assertEqual(ctx.exception.exit_code, 13)

    def test_init_exception_exit_13(self):
        def boom(_login, _password):
            raise RuntimeError("registry failed")

        env = {constants.ODPM_DB_ADMIN_PASSWORD_ENV: "pw"}
        with self.assertRaises(TenantDatabaseError) as ctx:
            self._run([DbState.EMPTY], environ=env, initialize=boom)
        self.assertEqual(ctx.exception.exit_code, 13)


def _creation() -> DbCreationParams:
    return DbCreationParams(
        create_demo=False,
        db_lang="en_US",
        db_default_admin_password="pw",
        db_default_admin_login="boss",
        db_country_code="US",
    )


class InitializeExistingDatabaseTests(unittest.TestCase):
    def test_odoo20_uses_modules_db(self):
        odoo = MagicMock()
        ops = OdooDbOps(odoo, odoo_dir="/x", creation=_creation(), int_odoo_version=20)
        ops.initialize_existing_database("t")
        odoo.modules.db._initialize_db.assert_called_once_with(
            "t",
            demo=False,
            user_login="boss",
            user_password="pw",
            lang="en_US",
            country_code="US",
        )
        odoo.service.db.exp_create_database.assert_not_called()

    def test_odoo18_signature_with_id(self):
        captured = {}

        def _initialize_db(id, db_name, demo, lang, user_password, login="admin",
                           country_code=None, phone=None):
            captured.update(id=id, db_name=db_name, login=login, demo=demo)

        odoo = SimpleNamespace(service=SimpleNamespace(db=SimpleNamespace(
            _initialize_db=_initialize_db)))
        ops = OdooDbOps(odoo, odoo_dir="/x", creation=_creation(), int_odoo_version=18)
        ops.initialize_existing_database("t")
        self.assertEqual(
            captured, {"id": None, "db_name": "t", "login": "boss", "demo": False}
        )

    def test_odoo19_signature_without_id(self):
        captured = {}

        def _initialize_db(db_name, demo, lang, user_password, login="admin",
                           country_code=None, phone=None):
            captured.update(db_name=db_name, password=user_password)

        odoo = SimpleNamespace(service=SimpleNamespace(db=SimpleNamespace(
            _initialize_db=_initialize_db)))
        ops = OdooDbOps(odoo, odoo_dir="/x", creation=_creation(), int_odoo_version=19)
        ops.initialize_existing_database("t")
        self.assertEqual(captured, {"db_name": "t", "password": "pw"})


class WaitForPostgresClusterTests(unittest.TestCase):
    def _config(self):
        return minimal_container_config(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
            odoo_config_data={"options": {}},
        )

    @patch.object(dispatch, "record_last_run_from_container")
    @patch.object(dispatch, "PostgresWaiter")
    def test_only_tenant_checked_without_allow_missing(self, waiter_cls, _record):
        waiter = waiter_cls.return_value
        dispatch.wait_for_postgres(
            self._config(),
            db_name="tenant",
            environ={"PGHOST": "pg", "PGUSER": "u", "PGPASSWORD": "p"},
        )
        waiter_cls.assert_called_once_with(
            host="pg", port=5432, timeout=60, check_interval=1
        )
        waiter.verify_postgres_credentials.assert_called_once_with(
            dbname="tenant", user="u", password="p"
        )

    @patch.object(dispatch, "record_last_run_from_container")
    @patch.object(dispatch, "PostgresWaiter")
    def test_unix_socket_skips_tcp_wait(self, waiter_cls, _record):
        dispatch.wait_for_postgres(
            self._config(),
            db_name="tenant",
            environ={"PGHOST": "/run/postgresql"},
        )
        waiter_cls.return_value.wait_for_postgres.assert_not_called()

    @patch.object(dispatch, "PostgresWaiter")
    def test_error_mentions_sources_and_keeps_exit_code(self, waiter_cls):
        waiter_cls.return_value.verify_postgres_credentials.side_effect = (
            PostgresError("auth failed", exit_code=11)
        )
        with self.assertRaises(PostgresError) as ctx:
            dispatch.wait_for_postgres(
                self._config(),
                db_name="tenant",
                environ={"PGHOST": "pg", "PGPASSWORD": "secret-value"},
            )
        self.assertEqual(ctx.exception.exit_code, 11)
        self.assertIn("host=pg (PGHOST)", str(ctx.exception))
        self.assertNotIn("secret-value", str(ctx.exception))

    @patch.object(dispatch, "PostgresWaiter")
    def test_wait_timeout_from_env(self, waiter_cls):
        with patch.object(dispatch, "record_last_run_from_container"):
            dispatch.wait_for_postgres(
                self._config(),
                db_name="tenant",
                environ={constants.ODPM_PG_WAIT_TIMEOUT_ENV: "5"},
            )
        self.assertEqual(waiter_cls.call_args.kwargs["timeout"], 5)


class ApplyOdooConfigListDbTests(unittest.TestCase):
    def test_cluster_keeps_list_db_from_conf(self):
        runtime = MagicMock(int_odoo_version=19)
        runtime.odoo_config_object = {"list_db": False}
        with tempfile.TemporaryDirectory() as tmp:
            apply_odoo_config(
                runtime,
                odoo_config_data={"options": {"list_db": "False"}},
                docker_path_odoo_conf=os.path.join(tmp, "odoo.conf"),
                force_list_db=False,
            )
        self.assertFalse(runtime.odoo_config_object["list_db"])


class BakeGuardTests(unittest.TestCase):
    def test_short_and_default_values_are_not_secrets(self):
        values = significant_secret_values(
            ["short", constants.POSTGRES_ODOO_PASS, "long-enough-secret"]
        )
        self.assertEqual(values, {"long-enough-secret"})

    def test_find_secret_in_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.txt").write_text("nothing", encoding="utf-8")
            Path(tmp, "sub").mkdir()
            Path(tmp, "sub", "b.py").write_text("PASSWORD='long-enough-secret'", encoding="utf-8")
            self.assertEqual(
                find_secret_in_context(tmp, {"long-enough-secret"}),
                os.path.join("sub", "b.py"),
            )
            self.assertIsNone(find_secret_in_context(tmp, {"other-secret-value"}))

    def test_ensure_raises_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x").write_text("long-enough-secret", encoding="utf-8")
            with patch.object(
                bake_secret_scan,
                "collect_bake_secret_values",
                return_value={"long-enough-secret"},
            ):
                with self.assertRaises(ConfigError):
                    bake_secret_scan.ensure_context_has_no_secrets(tmp, tmp, None)

    def test_container_config_strips_baked_passwords(self):
        config = minimal_container_config(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
            db_manager_password="master",
            odoo_config_data={"options": {"admin_passwd": "x", "db_password": "y"}},
        )
        config.strip_baked_secrets()
        self.assertEqual(config.db_manager_password, "")
        self.assertEqual(config.db_creation_data.db_default_admin_password, "")
        self.assertNotIn("admin_passwd", config.odoo_config_data["options"])
        self.assertEqual(config.odoo_config_data["options"]["db_password"], "")


class ClusterImageLayerTests(unittest.TestCase):
    def _host_ctx(self, scenario):
        return SimpleNamespace(
            policy=ScenarioPolicy.from_scenario(scenario),
            docker_layout=SimpleNamespace(docker_odoo_dir="/home/odoo/odoo"),
            project_settings=SimpleNamespace(platform_name="odoo"),
        )

    def test_cmd_line(self):
        line = cluster_cmd_line(self._host_ctx(constants.CLUSTER_SCENARIO))
        self.assertEqual(
            line,
            'CMD ["python3", "-m", "dev_project.inside_docker_app.run_odoo", '
            '"--", "/home/odoo/odoo/odoo-bin"]\n',
        )

    def test_app_fingerprint_differs_between_ci_and_cluster(self):
        program_dir = str(Path(__file__).resolve().parent.parent)
        kwargs = dict(
            program_dir=program_dir,
            parent_ref="p",
            developing_git_sha="s",
            secrets_baked=False,
        )
        ci = compute_app_fingerprint(self._host_ctx(constants.CI_SCENARIO), **kwargs)
        cluster = compute_app_fingerprint(
            self._host_ctx(constants.CLUSTER_SCENARIO), **kwargs
        )
        self.assertNotEqual(ci, cluster)


if __name__ == "__main__":
    unittest.main()
