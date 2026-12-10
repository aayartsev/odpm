"""Cluster instance modes (shared / single), bootstrap_only jobs and log masking."""

from __future__ import annotations

import io
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from dev_project import constants
from dev_project.container_config import ContainerConfig
from dev_project.inside_docker_app import cluster_runtime, secret_mask
from dev_project.inside_docker_app.exceptions import (
    ClusterConfigError,
    ContainerError,
    ModulesError,
    PostgresError,
)
from dev_project.inside_docker_app.odoo_checker import checker as checker_mod
from dev_project.inside_docker_app.odoo_checker import dispatch
from dev_project.inside_docker_app.odoo_checker import postgres_waiter as waiter_mod
from dev_project.inside_docker_app.odoo_checker.cluster_init import (
    ModuleRequest,
    apply_module_request,
    module_failure_exit_code,
    prepare_tenant_database,
)
from dev_project.inside_docker_app.odoo_checker.db_state import DbState
from dev_project.inside_docker_app.odoo_checker.module_ops import OdooModuleOps
from dev_project.inside_docker_app.odoo_checker.pg_params import resolve_pg_params
from dev_project.inside_docker_app.odoo_checker.postgres_waiter import (
    PostgresWaiter,
    is_connect_denied_error,
)

from tests.container_config_helpers import (
    minimal_container_config,
    minimal_container_config_dict,
)

OperationalError = type("OperationalError", (Exception,), {})
InterfaceError = type("InterfaceError", (Exception,), {})
TransactionRollbackError = type("TransactionRollbackError", (OperationalError,), {})
LockNotAvailable = type("LockNotAvailable", (OperationalError,), {})
DiskFull = type("DiskFull", (OperationalError,), {})
UserError = type("UserError", (Exception,), {})


class _ClusterStartCase(unittest.TestCase):
    """Temporary conf.d, runtime dir and addons with a few modules."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(secret_mask.clear_secrets)
        self.conf_d = os.path.join(self.tmp.name, "conf.d")
        os.makedirs(self.conf_d)
        self.addons = os.path.join(self.tmp.name, "addons")
        for name, manifest in (
            ("base", "__manifest__.py"),
            ("sale_ext", "__manifest__.py"),
            ("crm_ext", "__manifest__.py"),
            ("legacy_mod", "__openerp__.py"),
        ):
            Path(self.addons, name).mkdir(parents=True)
            Path(self.addons, name, manifest).write_text("{}", encoding="utf-8")
        Path(self.addons, "not_a_module").mkdir()
        self.environ = {
            constants.ODPM_ODOO_CONF_D_ENV: self.conf_d,
            constants.ODPM_RUNTIME_DIR_ENV: os.path.join(self.tmp.name, "runtime"),
            "PGUSER": "tenant_role",
        }

    def _config(self, **overrides) -> ContainerConfig:
        payload = {
            "odpm_scenario": constants.CLUSTER_SCENARIO,
            "venv_mode": constants.VENV_MODE_BAKED,
            "odoo_version": "18.0",
            "docker_dirs_with_addons": [self.addons],
            "odoo_config_data": {
                "options": {
                    "db_host": "",
                    "db_user": "",
                    "db_password": "",
                    "workers": "3",
                    "list_db": "False",
                    "dbfilter": "",
                }
            },
        }
        payload.update(overrides)
        return minimal_container_config(**payload)

    def _start(self, env=None, argv=("bin",), config=None):
        config = config or self._config()
        start = cluster_runtime.prepare_cluster_start(
            config, list(argv), {**self.environ, **(env or {})}
        )
        return start, config

    def _assert_config_error(self, env=None, argv=("bin",), config=None) -> str:
        with self.assertRaises(ClusterConfigError) as ctx:
            self._start(env, argv, config)
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_CLUSTER_CONFIG_INVALID)
        return str(ctx.exception)


class InstanceModeTests(_ClusterStartCase):
    def test_database_arg_without_mode_is_single(self):
        with self.assertLogs(level="WARNING") as logs:
            start, _ = self._start(argv=("bin", "-d", "acme"))
        self.assertEqual(start.instance_mode, constants.INSTANCE_MODE_SINGLE)
        self.assertIn(constants.ODPM_INSTANCE_MODE_ENV, "\n".join(logs.output))

    def test_pgdatabase_without_mode_is_single(self):
        start, config = self._start({"PGDATABASE": "acme"})
        self.assertEqual(start.instance_mode, constants.INSTANCE_MODE_SINGLE)
        self.assertEqual(start.odoo_argv[-2:], ["-d", "acme"])
        self.assertEqual(config.arguments, {"d": "acme"})

    def test_nothing_set_is_shared_with_warning(self):
        with self.assertLogs(level="WARNING") as logs:
            start, config = self._start()
        self.assertEqual(start.instance_mode, constants.INSTANCE_MODE_SHARED)
        self.assertIsNone(start.db_name)
        self.assertEqual(config.arguments, {})
        self.assertIn("shared", "\n".join(logs.output))

    def test_unknown_instance_mode(self):
        message = self._assert_config_error({constants.ODPM_INSTANCE_MODE_ENV: "foo"})
        self.assertIn("foo", message)

    def test_unknown_run_mode(self):
        message = self._assert_config_error({constants.ODPM_RUN_MODE_ENV: "foo"})
        self.assertIn(constants.ODPM_RUN_MODE_ENV, message)

    def test_run_mode_from_env(self):
        start, config = self._start(
            {constants.ODPM_RUN_MODE_ENV: constants.RUN_MODE_BOOTSTRAP_ONLY},
            argv=("bin", "-d", "acme"),
        )
        self.assertTrue(start.is_bootstrap_only)
        self.assertEqual(config.run_mode, constants.RUN_MODE_BOOTSTRAP_ONLY)


class DatabaseNameTests(_ClusterStartCase):
    shared = {constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SHARED}
    single = {constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SINGLE}
    bootstrap = {constants.ODPM_RUN_MODE_ENV: constants.RUN_MODE_BOOTSTRAP_ONLY}

    def test_shared_server_rejects_database_arg(self):
        message = self._assert_config_error(self.shared, argv=("bin", "-d", "acme"))
        self.assertIn("acme", message)

    def test_shared_bootstrap_accepts_database_arg(self):
        start, config = self._start(
            {**self.shared, **self.bootstrap}, argv=("bin", "-d", "acme")
        )
        self.assertEqual(start.db_name, "acme")
        self.assertEqual(config.arguments, {"d": "acme"})

    def test_bootstrap_without_database_arg(self):
        self._assert_config_error({**self.single, **self.bootstrap})

    def test_bootstrap_pgdatabase_alone_is_rejected(self):
        for mode in (self.single, self.shared):
            with self.subTest(mode=mode):
                message = self._assert_config_error(
                    {**mode, **self.bootstrap, "PGDATABASE": "acme"}
                )
                self.assertIn("PGDATABASE", message)

    def test_shared_server_ignores_pgdatabase(self):
        with self.assertLogs(level="WARNING") as logs:
            start, config = self._start({**self.shared, "PGDATABASE": "acme"})
        self.assertIsNone(start.db_name)
        self.assertNotIn("-d", start.odoo_argv)
        self.assertEqual(config.arguments, {})
        self.assertIn("acme", "\n".join(logs.output))

    def test_shared_needs_odoo_16(self):
        message = self._assert_config_error(
            self.shared, config=self._config(odoo_version="15.0")
        )
        self.assertIn("16", message)

    def test_single_works_on_odoo_15(self):
        start, _ = self._start(
            {**self.single, "PGDATABASE": "acme"},
            config=self._config(odoo_version="15.0"),
        )
        self.assertEqual(start.db_name, "acme")


class OdooConfByModeTests(_ClusterStartCase):
    shared = {constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SHARED}

    def test_shared_conf(self):
        _, config = self._start(self.shared, config=self._config(odoo_version="20.0"))
        options = config.odoo_config_data["options"]
        self.assertEqual(options["dbfilter"], "^%d$")
        self.assertEqual(options["list_db"], "False")
        for key in ("db_user", "db_password", "db_system"):
            self.assertNotIn(key, options)

    def test_dbfilter_override(self):
        _, config = self._start(
            {**self.shared, constants.ODPM_DBFILTER_ENV: "^aktta_%d$"}
        )
        self.assertEqual(config.odoo_config_data["options"]["dbfilter"], "^aktta_%d$")

    def test_dbfilter_in_conf_d_rejected(self):
        Path(self.conf_d, "10.conf").write_text(
            "[options]\ndbfilter = .*\n", encoding="utf-8"
        )
        message = self._assert_config_error(self.shared)
        self.assertIn("dbfilter", message)

    def test_single_ignores_dbfilter_override(self):
        with self.assertLogs(level="WARNING") as logs:
            _, config = self._start(
                {"PGDATABASE": "acme", constants.ODPM_DBFILTER_ENV: "^x$"}
            )
        self.assertEqual(config.odoo_config_data["options"]["dbfilter"], "")
        self.assertIn(constants.ODPM_DBFILTER_ENV, "\n".join(logs.output))

    def test_shared_without_role(self):
        environ = {key: value for key, value in self.environ.items() if key != "PGUSER"}
        self.environ = environ
        message = self._assert_config_error(self.shared)
        self.assertIn("PGUSER", message)

    def test_single_unchanged_on_odoo20(self):
        _, config = self._start(
            {"PGDATABASE": "acme"}, config=self._config(odoo_version="20.0")
        )
        options = config.odoo_config_data["options"]
        self.assertEqual(options["db_system"], "acme")
        self.assertEqual(options["dbfilter"], "")
        self.assertNotIn("db_user", options)
        self.assertNotIn("gevent_port", options)
        self.assertEqual(options["workers"], "3")


class SharedDefaultsLayeringTests(_ClusterStartCase):
    shared = {constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SHARED}

    def test_mode_defaults_beat_project_odoo_conf(self):
        _, config = self._start(self.shared)
        options = config.odoo_config_data["options"]
        self.assertEqual(options["workers"], "2")
        self.assertEqual(options["gevent_port"], "8072")

    def test_manifest_key_is_not_overwritten(self):
        config = self._config(odoo_conf_manifest_keys=["workers"])
        _, config = self._start(self.shared, config=config)
        options = config.odoo_config_data["options"]
        self.assertEqual(options["workers"], "3")
        self.assertEqual(options["gevent_port"], "8072")

    def test_conf_d_beats_manifest(self):
        Path(self.conf_d, "10.conf").write_text(
            "[options]\nworkers = 6\n", encoding="utf-8"
        )
        config = self._config(odoo_conf_manifest_keys=["workers"])
        _, config = self._start(self.shared, config=config)
        self.assertEqual(config.odoo_config_data["options"]["workers"], "6")

    def test_single_has_no_mode_defaults(self):
        _, config = self._start({"PGDATABASE": "acme"})
        options = config.odoo_config_data["options"]
        self.assertEqual(options["workers"], "3")
        self.assertNotIn("gevent_port", options)

    def test_old_container_config_has_empty_manifest_keys(self):
        payload = minimal_container_config_dict(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
        )
        payload.pop("odoo_conf_manifest_keys", None)
        self.assertEqual(ContainerConfig.from_dict(payload).odoo_conf_manifest_keys, [])

    def test_manifest_keys_round_trip(self):
        config = self._config(odoo_conf_manifest_keys=["workers"])
        restored = ContainerConfig.from_dict(config.to_dict())
        self.assertEqual(restored.odoo_conf_manifest_keys, ["workers"])


class StartLogLineTests(_ClusterStartCase):
    def test_line_has_modes_port_and_no_password(self):
        env = {
            constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SHARED,
            "PGPASSWORD": "pg-secret-value",
        }
        with self.assertLogs(level="INFO") as logs:
            self._start(env)
        line = next(item for item in logs.output if "8072" in item)
        self.assertIn("shared", line)
        self.assertIn(constants.RUN_MODE_ODOO, line)
        self.assertIn("PGUSER", line)
        self.assertNotIn("pg-secret-value", "\n".join(logs.output))


class ModuleVariablesTests(_ClusterStartCase):
    bootstrap = {
        constants.ODPM_RUN_MODE_ENV: constants.RUN_MODE_BOOTSTRAP_ONLY,
        constants.ODPM_INSTANCE_MODE_ENV: constants.INSTANCE_MODE_SINGLE,
    }
    argv = ("bin", "-d", "acme")

    def test_ignored_in_run_mode_odoo(self):
        for mode in (constants.INSTANCE_MODE_SHARED, constants.INSTANCE_MODE_SINGLE):
            with self.subTest(mode=mode):
                env = {
                    constants.ODPM_INSTANCE_MODE_ENV: mode,
                    constants.ODPM_INIT_MODULES_ENV: "sale_ext",
                    constants.ODPM_UPDATE_MODULES_ENV: "missing_mod",
                    "PGDATABASE": "acme",
                }
                with self.assertLogs(level="WARNING") as logs:
                    start, _ = self._start(env)
                self.assertFalse(start.has_module_work)
                self.assertIn(constants.ODPM_INIT_MODULES_ENV, "\n".join(logs.output))

    def test_lists_parsed(self):
        start, _ = self._start(
            {
                **self.bootstrap,
                constants.ODPM_INIT_MODULES_ENV: " sale_ext, legacy_mod,,sale_ext ",
                constants.ODPM_UPDATE_MODULES_ENV: "crm_ext",
            },
            argv=self.argv,
        )
        self.assertEqual(start.init_modules, ("sale_ext", "legacy_mod"))
        self.assertEqual(start.update_modules, ("crm_ext",))
        self.assertFalse(start.update_all)

    def test_update_all(self):
        start, _ = self._start(
            {**self.bootstrap, constants.ODPM_UPDATE_MODULES_ENV: "all"},
            argv=self.argv,
        )
        self.assertTrue(start.update_all)

    def test_update_all_mixed_with_names(self):
        self._assert_config_error(
            {**self.bootstrap, constants.ODPM_UPDATE_MODULES_ENV: "all,sale_ext"},
            argv=self.argv,
        )

    def test_init_all_rejected(self):
        message = self._assert_config_error(
            {**self.bootstrap, constants.ODPM_INIT_MODULES_ENV: "all"}, argv=self.argv
        )
        self.assertIn(constants.ODPM_INIT_MODULES_ENV, message)

    def test_unknown_module_rejected(self):
        for env_name in (
            constants.ODPM_INIT_MODULES_ENV,
            constants.ODPM_UPDATE_MODULES_ENV,
        ):
            with self.subTest(env=env_name):
                message = self._assert_config_error(
                    {**self.bootstrap, env_name: "sale_ext,not_a_module"},
                    argv=self.argv,
                )
                self.assertIn("not_a_module", message)
                self.assertNotIn("sale_ext,", message)


class WaitForPostgresByModeTests(unittest.TestCase):
    def _config(self):
        return minimal_container_config(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
            odoo_config_data={"options": {}},
        )

    def _start(self, instance_mode, run_mode, db_name):
        return cluster_runtime.ClusterStart(
            instance_mode=instance_mode,
            run_mode=run_mode,
            db_name=db_name,
            pg_params=resolve_pg_params({}, {"PGHOST": "pg", "PGUSER": "u"}),
            odoo_argv=["bin"],
        )

    def _checked_dbs(self, waiter_cls):
        return [
            call.kwargs["dbname"]
            for call in waiter_cls.return_value.verify_postgres_credentials.call_args_list
        ]

    @patch.object(dispatch, "record_last_run_from_container")
    @patch.object(dispatch, "PostgresWaiter")
    def test_shared_server_checks_postgres_only(self, waiter_cls, _record):
        start = self._start(
            constants.INSTANCE_MODE_SHARED, constants.RUN_MODE_ODOO, None
        )
        dispatch.wait_for_postgres(self._config(), cluster_start=start, environ={})
        self.assertEqual(self._checked_dbs(waiter_cls), ["postgres"])

    @patch.object(dispatch, "record_last_run_from_container")
    @patch.object(dispatch, "PostgresWaiter")
    def test_shared_bootstrap_checks_postgres_and_tenant(self, waiter_cls, _record):
        start = self._start(
            constants.INSTANCE_MODE_SHARED, constants.RUN_MODE_BOOTSTRAP_ONLY, "acme"
        )
        dispatch.wait_for_postgres(
            self._config(), db_name="acme", cluster_start=start, environ={}
        )
        self.assertEqual(self._checked_dbs(waiter_cls), ["postgres", "acme"])

    @patch.object(dispatch, "record_last_run_from_container")
    @patch.object(dispatch, "PostgresWaiter")
    def test_single_checks_tenant_only(self, waiter_cls, _record):
        start = self._start(
            constants.INSTANCE_MODE_SINGLE, constants.RUN_MODE_ODOO, "acme"
        )
        dispatch.wait_for_postgres(
            self._config(), db_name="acme", cluster_start=start, environ={}
        )
        self.assertEqual(self._checked_dbs(waiter_cls), ["acme"])

    @patch.object(dispatch, "PostgresWaiter")
    def test_shared_postgres_denied_stops_before_tenant(self, waiter_cls):
        waiter_cls.return_value.verify_postgres_credentials.side_effect = PostgresError(
            "denied", exit_code=constants.EXIT_POSTGRES_AUTH_FAILED
        )
        start = self._start(
            constants.INSTANCE_MODE_SHARED, constants.RUN_MODE_BOOTSTRAP_ONLY, "acme"
        )
        with self.assertRaises(PostgresError) as ctx:
            dispatch.wait_for_postgres(
                self._config(), db_name="acme", cluster_start=start, environ={}
            )
        self.assertEqual(ctx.exception.exit_code, 11)
        self.assertEqual(self._checked_dbs(waiter_cls), ["postgres"])
        call = waiter_cls.return_value.verify_postgres_credentials.call_args
        self.assertIn("postgres", call.kwargs["denied_message"])
        self.assertIn("postgres", call.kwargs["missing_message"])


class ConnectDeniedTests(unittest.TestCase):
    def _verify(self, error: Exception, **kwargs):
        fake_psycopg2 = MagicMock()
        fake_psycopg2.OperationalError = OperationalError
        fake_psycopg2.connect.side_effect = error
        waiter = PostgresWaiter(host="db", timeout=5, check_interval=0.01)
        with patch.dict("sys.modules", {"psycopg2": fake_psycopg2}):
            with self.assertRaises(PostgresError) as ctx:
                waiter.verify_postgres_credentials("postgres", "u", "p", **kwargs)
        return ctx.exception

    def test_denied_by_text_is_exit_11(self):
        exc = self._verify(
            OperationalError('FATAL:  permission denied for database "postgres"')
        )
        self.assertEqual(exc.exit_code, constants.EXIT_POSTGRES_AUTH_FAILED)

    def test_denied_by_pgcode(self):
        error = OperationalError("localized text")
        error.pgcode = "42501"
        self.assertTrue(is_connect_denied_error(error))
        self.assertEqual(self._verify(error).exit_code, 11)

    def test_pgcode_wins_over_text(self):
        error = OperationalError("permission denied for database x")
        error.pgcode = "57P03"
        self.assertFalse(is_connect_denied_error(error))

    def test_custom_messages(self):
        exc = self._verify(
            OperationalError("permission denied for database postgres"),
            denied_message="shared needs postgres",
        )
        self.assertEqual(str(exc), "shared needs postgres")
        missing = self._verify(
            OperationalError('database "postgres" does not exist'),
            missing_message="no service db",
        )
        self.assertEqual(missing.exit_code, constants.EXIT_TENANT_DB_MISSING)
        self.assertEqual(str(missing), "no service db")

    @patch.object(dispatch, "record_last_run_from_container")
    def test_developer_scenario_gets_exit_11(self, _record):
        fake_psycopg2 = MagicMock()
        fake_psycopg2.OperationalError = OperationalError
        fake_psycopg2.connect.side_effect = OperationalError(
            "permission denied for database postgres"
        )
        config = minimal_container_config(odoo_config_data={"options": {}})
        with patch.dict("sys.modules", {"psycopg2": fake_psycopg2}), patch.object(
            waiter_mod.PostgresWaiter, "wait_for_postgres"
        ):
            with self.assertRaises(PostgresError) as ctx:
                dispatch.wait_for_postgres(config, environ={"PGHOST": "db"})
        self.assertEqual(ctx.exception.exit_code, 11)


class _FakeModuleOps:
    def __init__(self, installed, *, fail_on=None, error=None):
        self.installed = set(installed)
        self.calls: list[tuple[str, object]] = []
        self.fail_on = fail_on
        self.error = error

    def installed_modules(self):
        self.calls.append(("installed", None))
        return set(self.installed)

    def install(self, names):
        self.calls.append(("install", list(names)))
        if self.fail_on == "install":
            raise self.error
        self.installed.update(names)

    def upgrade(self, names):
        self.calls.append(("upgrade", None if names is None else list(names)))
        if self.fail_on == "upgrade":
            raise self.error


class ApplyModuleRequestTests(unittest.TestCase):
    def _apply(self, request, ops, *, fresh=False):
        apply_module_request("acme", request, ops, fresh_database=fresh)
        return [call for call in ops.calls if call[0] != "installed"]

    def test_installs_missing_and_updates_the_rest(self):
        ops = _FakeModuleOps({"base", "sale_ext"})
        with self.assertLogs(level="INFO") as logs:
            calls = self._apply(
                ModuleRequest(
                    init_modules=("sale_ext", "crm_ext"),
                    update_modules=("sale_ext", "crm_ext"),
                ),
                ops,
            )
        self.assertEqual(calls, [("install", ["crm_ext"]), ("upgrade", ["sale_ext"])])
        output = "\n".join(logs.output)
        self.assertIn("crm_ext", output)
        self.assertRegex(output, r"\d+\.\d")

    def test_fresh_database_skips_update(self):
        ops = _FakeModuleOps({"base"})
        calls = self._apply(
            ModuleRequest(init_modules=("sale_ext",), update_modules=("base",)),
            ops,
            fresh=True,
        )
        self.assertEqual(calls, [("install", ["sale_ext"])])

    def test_not_installed_update_warns_and_skips(self):
        ops = _FakeModuleOps({"base"})
        with self.assertLogs(level="WARNING") as logs:
            calls = self._apply(ModuleRequest(update_modules=("crm_ext",)), ops)
        self.assertEqual(calls, [])
        self.assertIn("crm_ext", "\n".join(logs.output))

    def test_update_all(self):
        ops = _FakeModuleOps({"base"})
        calls = self._apply(ModuleRequest(update_all=True), ops)
        self.assertEqual(calls, [("upgrade", None)])

    def test_install_error_exit_15(self):
        ops = _FakeModuleOps({"base"}, fail_on="install", error=RuntimeError("bad"))
        with self.assertRaises(ModulesError) as ctx:
            self._apply(ModuleRequest(init_modules=("sale_ext",)), ops)
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_MODULES_FAILED)

    def test_update_operational_error_exit_10(self):
        ops = _FakeModuleOps(
            {"base"}, fail_on="upgrade", error=TransactionRollbackError("deadlock")
        )
        with self.assertRaises(PostgresError) as ctx:
            self._apply(ModuleRequest(update_modules=("base",)), ops)
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_POSTGRES_UNAVAILABLE)


class ModuleFailureExitCodeTests(unittest.TestCase):
    @staticmethod
    def _chained(outer: Exception, inner: Exception, *, cause: bool) -> Exception:
        try:
            try:
                raise inner
            except Exception as exc:
                if cause:
                    raise outer from exc
                raise outer  # noqa: B904  # implicit __context__ is under test
        except Exception as caught:
            return caught

    def test_codes(self):
        cases = {
            "plain error": (RuntimeError("x"), 15),
            "operational": (OperationalError("closed"), 10),
            "interface": (InterfaceError("connection already closed"), 10),
            "rollback": (TransactionRollbackError("deadlock"), 10),
            "lock timeout": (LockNotAvailable("lock timeout"), 10),
            "disk full": (DiskFull("no space"), 1),
        }
        for label, (error, code) in cases.items():
            with self.subTest(label):
                self.assertEqual(module_failure_exit_code(error), code)

    def test_cause_chain(self):
        error = self._chained(
            RuntimeError("odoo"), OperationalError("server closed"), cause=True
        )
        self.assertEqual(module_failure_exit_code(error), 10)

    def test_context_chain_user_error_about_cron(self):
        error = self._chained(
            UserError("Odoo is currently processing a scheduled action"),
            LockNotAvailable("could not obtain lock"),
            cause=False,
        )
        self.assertEqual(module_failure_exit_code(error), 10)

    def test_interface_error_in_context(self):
        error = self._chained(
            ValueError("x"), InterfaceError("connection already closed"), cause=False
        )
        self.assertEqual(module_failure_exit_code(error), 10)

    def test_disk_full_in_chain(self):
        error = self._chained(RuntimeError("x"), DiskFull("no space"), cause=True)
        self.assertEqual(module_failure_exit_code(error), 1)


class BootstrapTableTests(unittest.TestCase):
    """prepare_tenant_database with module requests, by database state."""

    def _run(self, states, *, environ=None, request=None, ops=None):
        init_calls: list[tuple[str, str]] = []
        pending = list(states)
        ops = ops or _FakeModuleOps({"base"})
        factory_calls: list[int] = []

        def module_operations():
            factory_calls.append(1)
            return ops

        with patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init.DbInitLock"
        ) as lock_cls, patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init._read_state",
            side_effect=lambda _c: (pending.pop(0), "test"),
        ):
            lock_cls.return_value.__enter__.return_value = None
            lock_cls.return_value.__exit__.return_value = False
            prepare_tenant_database(
                "acme",
                resolve_pg_params({}, {}),
                environ=environ or {},
                default_admin_login="admin",
                initialize=lambda login, password: init_calls.append((login, password)),
                connect=lambda **_kw: MagicMock(),
                modules=request or ModuleRequest(),
                module_operations=module_operations,
            )
        return init_calls, factory_calls, ops

    def test_ready_without_variables_does_nothing(self):
        with patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init.tenant_admin_credentials"
        ) as credentials:
            init_calls, factory_calls, _ = self._run([DbState.READY])
        self.assertEqual(init_calls, [])
        self.assertEqual(factory_calls, [])
        credentials.assert_not_called()

    def test_ready_installs_without_admin_password(self):
        with patch(
            "dev_project.inside_docker_app.odoo_checker.cluster_init.tenant_admin_credentials"
        ) as credentials:
            init_calls, _, ops = self._run(
                [DbState.READY], request=ModuleRequest(init_modules=("sale_ext",))
            )
        self.assertEqual(init_calls, [])
        self.assertIn(("install", ["sale_ext"]), ops.calls)
        credentials.assert_not_called()

    def test_empty_initializes_then_installs_without_update(self):
        env = {constants.ODPM_DB_ADMIN_PASSWORD_ENV: "pw-123456"}
        init_calls, _, ops = self._run(
            [DbState.EMPTY, DbState.READY],
            environ=env,
            request=ModuleRequest(init_modules=("sale_ext",), update_all=True),
        )
        self.assertEqual(init_calls, [("admin", "pw-123456")])
        self.assertEqual(
            [call for call in ops.calls if call[0] != "installed"],
            [("install", ["sale_ext"])],
        )

    def test_empty_without_admin_password_exit_14(self):
        with self.assertRaises(ClusterConfigError):
            self._run([DbState.EMPTY], request=ModuleRequest(init_modules=("sale_ext",)))

    def test_install_failure_exit_15(self):
        ops = _FakeModuleOps({"base"}, fail_on="install", error=RuntimeError("bad"))
        with self.assertRaises(ContainerError) as ctx:
            self._run(
                [DbState.READY], request=ModuleRequest(init_modules=("sale_ext",)), ops=ops
            )
        self.assertEqual(ctx.exception.exit_code, 15)


class OdooModuleOpsTests(unittest.TestCase):
    def _odoo(self):
        cursor = MagicMock()
        registry = MagicMock()
        registry.cursor.return_value.__enter__.return_value = cursor
        registry.cursor.return_value.__exit__.return_value = False
        registry_class = MagicMock()
        registry_class.new.return_value = registry
        events: list[str] = []
        cursor.execute.side_effect = lambda query, params=None: events.append(
            f"sql:{query}:{params}"
        )
        module_model = MagicMock()
        module_model.search.return_value.button_immediate_install.side_effect = (
            lambda: events.append("install")
        )
        module_model.search.return_value.button_immediate_upgrade.side_effect = (
            lambda: events.append("upgrade")
        )
        env = MagicMock()
        env.cr = cursor
        env.__getitem__.return_value = module_model
        odoo = SimpleNamespace(
            __name__="odoo",
            modules=SimpleNamespace(registry=SimpleNamespace(Registry=registry_class)),
            api=SimpleNamespace(Environment=MagicMock(return_value=env)),
        )
        return odoo, events, registry_class

    def test_cron_lock_before_install_and_upgrade(self):
        odoo, events, registry_class = self._odoo()
        ops = OdooModuleOps(odoo, "acme", lock_timeout=900)
        ops.install(["sale_ext"])
        ops.upgrade(["sale_ext"])
        expected_lock = [
            "sql:SELECT set_config('lock_timeout', %s, true):('900s',)",
            "sql:SELECT 1 FROM ir_cron FOR UPDATE:None",
        ]
        self.assertEqual(events[:3], [*expected_lock, "install"])
        self.assertEqual(events[3:], [*expected_lock, "upgrade"])
        registry_class.new.assert_called_with("acme")


class CheckerByModeTests(unittest.TestCase):
    def _run(self, start):
        config = minimal_container_config(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
            odoo_config_data={"options": {}},
            arguments={"d": start.db_name} if start.db_name else {},
        )
        runtime = MagicMock()
        passlib_stub = MagicMock()
        with patch.dict(
            sys.modules, {"passlib": passlib_stub, "passlib.hash": passlib_stub}
        ), patch.object(checker_mod, "wait_for_postgres") as wait, patch.object(
            checker_mod, "load_odoo_runtime", return_value=runtime
        ), patch.object(checker_mod, "apply_odoo_config") as apply_conf, patch.object(
            checker_mod, "encrypt_odoo_password", return_value="hash"
        ), patch.object(
            checker_mod, "master_password", return_value="m"
        ) as master, patch.object(
            checker_mod, "prepare_tenant_database"
        ) as prepare:
            checker_mod.OdooChecker(config, cluster_start=start)
        return wait, apply_conf, master, prepare

    def _start(self, instance_mode, run_mode, db_name, **modules):
        return cluster_runtime.ClusterStart(
            instance_mode=instance_mode,
            run_mode=run_mode,
            db_name=db_name,
            pg_params=resolve_pg_params({}, {}),
            odoo_argv=["bin"],
            **modules,
        )

    def test_shared_server_skips_tenant_preparation(self):
        start = self._start(constants.INSTANCE_MODE_SHARED, constants.RUN_MODE_ODOO, None)
        _wait, apply_conf, master, prepare = self._run(start)
        prepare.assert_not_called()
        apply_conf.assert_called_once()
        self.assertTrue(master.call_args.kwargs["warn_random"])

    def test_bootstrap_passes_modules_and_no_random_password_warning(self):
        start = self._start(
            constants.INSTANCE_MODE_SHARED,
            constants.RUN_MODE_BOOTSTRAP_ONLY,
            "acme",
            init_modules=("sale_ext",),
            update_all=True,
        )
        _wait, _apply, master, prepare = self._run(start)
        self.assertFalse(master.call_args.kwargs["warn_random"])
        self.assertEqual(
            prepare.call_args.kwargs["modules"],
            ModuleRequest(init_modules=("sale_ext",), update_all=True),
        )

    def test_single_server_has_no_module_work(self):
        start = self._start(constants.INSTANCE_MODE_SINGLE, constants.RUN_MODE_ODOO, "acme")
        _wait, _apply, _master, prepare = self._run(start)
        self.assertFalse(prepare.call_args.kwargs["modules"])


class LogMaskingTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = logging.getLogRecordFactory()
        self.addCleanup(logging.setLogRecordFactory, factory)
        self.addCleanup(secret_mask.clear_secrets)
        secret_mask.install_log_masking()
        self.logger = logging.getLogger("odpm.test.masking")
        self.logger.propagate = False
        self.logger.setLevel(logging.INFO)
        self.stream = io.StringIO()
        self._set_handler()

    def _set_handler(self) -> None:
        for handler in list(self.logger.handlers):
            self.logger.removeHandler(handler)
        handler = logging.StreamHandler(self.stream)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        self.logger.addHandler(handler)
        self.addCleanup(self.logger.removeHandler, handler)

    def test_known_values_and_password_assignments(self):
        secret_mask.register_secret("pg-secret-value")
        long_tail = "x" * 5000
        self.logger.error(
            "connect failed: %s dsn=%s %s",
            "pg-secret-value",
            "host=db password=inline-secret user=u",
            long_tail,
        )
        output = self.stream.getvalue()
        self.assertNotIn("pg-secret-value", output)
        self.assertNotIn("inline-secret", output)
        self.assertIn("password=***", output)
        self.assertIn(long_tail, output)

    def test_traceback_is_masked(self):
        secret_mask.register_secret("trace-secret")
        try:
            raise RuntimeError("failed with trace-secret")
        except RuntimeError:
            self.logger.exception("boom")
        output = self.stream.getvalue()
        self.assertIn("Traceback", output)
        self.assertNotIn("trace-secret", output)

    def test_secrets_read_after_install(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write("file-secret-value\n")
        self.addCleanup(os.unlink, handle.name)
        value = cluster_runtime.read_secret(
            constants.ODPM_DB_ADMIN_PASSWORD_ENV,
            {f"{constants.ODPM_DB_ADMIN_PASSWORD_ENV}_FILE": handle.name},
        )
        random_master = cluster_runtime.master_password({}, warn_random=False)
        self.logger.info("values %s %s", value, random_master)
        output = self.stream.getvalue()
        self.assertNotIn("file-secret-value", output)
        self.assertNotIn(random_master, output)

    def test_survives_new_handlers_and_odoo_like_factory(self):
        secret_mask.register_secret("handler-secret")
        old_factory = logging.getLogRecordFactory()

        def odoo_factory(*args, **kwargs):
            record = old_factory(*args, **kwargs)
            record.perf_info = ""
            return record

        logging.setLogRecordFactory(odoo_factory)
        self._set_handler()
        self.logger.warning("value handler-secret")
        output = self.stream.getvalue()
        self.assertNotIn("handler-secret", output)
        self.assertIn("***", output)

    def test_no_random_master_password_warning_when_disabled(self):
        with self.assertNoLogs(level="WARNING"):
            cluster_runtime.master_password({}, warn_random=False)


if __name__ == "__main__":
    unittest.main()
