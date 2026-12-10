"""Cluster pod database checks against a real PostgreSQL (ADR-031).

The application role has no CREATEDB and no CONNECT on ``postgres``: the pod
must work with the tenant database only. Odoo itself is not started here.

Run: ODPM_RUN_CLUSTER_INTEGRATION=1 python3 -m unittest tests.integration.test_cluster_postgres -v
(needs docker and psycopg2 on the host).
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import socket
import subprocess
import threading
import time
import unittest
import uuid

from dev_project import constants
from dev_project.inside_docker_app.cluster_runtime import ClusterStart
from dev_project.inside_docker_app.exceptions import PostgresError
from dev_project.inside_docker_app.odoo_checker.cluster_init import (
    ModuleRequest,
    prepare_tenant_database,
)
from dev_project.inside_docker_app.odoo_checker.db_state import (
    DbInitLock,
    DbState,
    detect_db_state,
)
from dev_project.inside_docker_app.odoo_checker.dispatch import wait_for_postgres
from dev_project.inside_docker_app.odoo_checker.pg_params import resolve_pg_params
from tests.container_config_helpers import minimal_container_config

POSTGRES_IMAGE = os.environ.get("ODPM_CLUSTER_IT_POSTGRES_IMAGE", "postgres:17")
SUPERUSER_PASSWORD = "it-superuser"
APP_PASSWORD = "it-app-password"


def _skip_reason() -> str | None:
    if os.environ.get("ODPM_RUN_CLUSTER_INTEGRATION") != "1":
        return "set ODPM_RUN_CLUSTER_INTEGRATION=1"
    if shutil.which("docker") is None:
        return "docker not found"
    if importlib.util.find_spec("psycopg2") is None:
        return "psycopg2 not installed"
    return None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipIf(_skip_reason() is not None, _skip_reason() or "")
class ClusterPostgresIntegrationTests(unittest.TestCase):
    container: str
    port: int

    @classmethod
    def setUpClass(cls) -> None:
        import psycopg2  # type: ignore  # noqa: PLC0415  # optional

        cls.port = _free_port()
        cls.container = f"odpm-cluster-it-{uuid.uuid4().hex[:8]}"
        subprocess.run(
            [
                "docker", "run", "-d", "--rm", "--name", cls.container,
                "-e", f"POSTGRES_PASSWORD={SUPERUSER_PASSWORD}",
                "-p", f"127.0.0.1:{cls.port}:5432",
                POSTGRES_IMAGE,
            ],
            check=True,
            capture_output=True,
        )
        deadline = time.monotonic() + 60
        while True:
            try:
                admin = psycopg2.connect(
                    host="127.0.0.1", port=cls.port, user="postgres",
                    password=SUPERUSER_PASSWORD, dbname="postgres",
                )
                break
            except psycopg2.OperationalError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(1)
        admin.autocommit = True
        with admin.cursor() as cursor:
            cursor.execute(
                "CREATE ROLE app LOGIN NOCREATEDB PASSWORD %s", (APP_PASSWORD,)
            )
            cursor.execute("CREATE DATABASE tenant_empty OWNER app")
            cursor.execute("CREATE DATABASE tenant_partial OWNER app")
            cursor.execute("CREATE DATABASE tenant_concurrent OWNER app")
            cursor.execute("REVOKE CONNECT ON DATABASE postgres FROM PUBLIC")
        admin.close()
        partial = psycopg2.connect(
            host="127.0.0.1", port=cls.port, user="app",
            password=APP_PASSWORD, dbname="tenant_partial",
        )
        partial.autocommit = True
        with partial.cursor() as cursor:
            cursor.execute("CREATE TABLE leftover (id int)")
        partial.close()

    @classmethod
    def tearDownClass(cls) -> None:
        subprocess.run(
            ["docker", "rm", "-f", cls.container], capture_output=True, check=False
        )

    def _environ(self, **extra: str) -> dict[str, str]:
        return {
            "PGHOST": "127.0.0.1",
            "PGPORT": str(self.port),
            "PGUSER": "app",
            "PGPASSWORD": APP_PASSWORD,
            constants.ODPM_PG_WAIT_TIMEOUT_ENV: "10",
            **extra,
        }

    def _config(self):
        return minimal_container_config(
            odpm_scenario=constants.CLUSTER_SCENARIO,
            venv_mode=constants.VENV_MODE_BAKED,
            odoo_config_data={"options": {}},
        )

    def _connect(self, dbname: str):
        import psycopg2  # type: ignore  # noqa: PLC0415  # optional

        connection = psycopg2.connect(
            host="127.0.0.1", port=self.port, user="app",
            password=APP_PASSWORD, dbname=dbname,
        )
        connection.autocommit = True
        return connection

    def test_app_role_cannot_reach_postgres_database(self):
        import psycopg2  # type: ignore  # noqa: PLC0415  # optional

        with self.assertRaises(psycopg2.OperationalError):
            self._connect("postgres")

    def test_wait_checks_only_tenant_database(self):
        params = wait_for_postgres(
            self._config(), db_name="tenant_empty", environ=self._environ()
        )
        self.assertEqual(params.host.source, "PGHOST")

    def test_missing_tenant_database_exit_12(self):
        with self.assertRaises(PostgresError) as ctx:
            wait_for_postgres(
                self._config(), db_name="no_such_tenant", environ=self._environ()
            )
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_TENANT_DB_MISSING)

    def test_wrong_password_exit_11(self):
        with self.assertRaises(PostgresError) as ctx:
            wait_for_postgres(
                self._config(),
                db_name="tenant_empty",
                environ=self._environ(PGPASSWORD="wrong"),
            )
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_POSTGRES_AUTH_FAILED)

    def test_states_of_empty_and_partial_databases(self):
        for dbname, expected in (
            ("tenant_empty", DbState.EMPTY),
            ("tenant_partial", DbState.PARTIAL),
        ):
            connection = self._connect(dbname)
            with connection.cursor() as cursor:
                state, _reason = detect_db_state(cursor)
            connection.close()
            self.assertIs(state, expected, dbname)

    def test_init_lock_is_exclusive_between_pods(self):
        first = DbInitLock(self._connect("tenant_empty"), "tenant_empty", timeout=5)
        first.acquire()
        try:
            second = DbInitLock(
                self._connect("tenant_empty"),
                "tenant_empty",
                timeout=1,
                poll_interval=0.2,
            )
            with self.assertRaises(PostgresError) as ctx:
                second.acquire()
            self.assertEqual(
                ctx.exception.exit_code, constants.EXIT_POSTGRES_UNAVAILABLE
            )
        finally:
            first.release()
        third = DbInitLock(self._connect("tenant_empty"), "tenant_empty", timeout=1)
        with third:
            pass

    def test_shared_without_connect_on_postgres_exit_11(self):
        start = ClusterStart(
            instance_mode=constants.INSTANCE_MODE_SHARED,
            run_mode=constants.RUN_MODE_ODOO,
            db_name=None,
            pg_params=resolve_pg_params({}, self._environ()),
            odoo_argv=["bin"],
        )
        with self.assertRaises(PostgresError) as ctx:
            wait_for_postgres(
                self._config(), environ=self._environ(), cluster_start=start
            )
        self.assertEqual(ctx.exception.exit_code, constants.EXIT_POSTGRES_AUTH_FAILED)

    def _mark_ready(self, dbname: str) -> None:
        connection = self._connect(dbname)
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE ir_module_module (name varchar, state varchar)"
            )
            cursor.execute("INSERT INTO ir_module_module VALUES ('base', 'installed')")
        connection.close()

    def _bootstrap(self, dbname: str, initialize, environ=None) -> list[int]:
        module_factory_calls: list[int] = []
        prepare_tenant_database(
            dbname,
            resolve_pg_params({}, self._environ()),
            environ=environ if environ is not None else self._environ(
                **{constants.ODPM_DB_ADMIN_PASSWORD_ENV: "it-admin"}
            ),
            default_admin_login="admin",
            initialize=initialize,
            modules=ModuleRequest(),
            module_operations=lambda: module_factory_calls.append(1),
        )
        return module_factory_calls

    def test_concurrent_bootstrap_jobs_initialize_once(self):
        init_calls: list[str] = []
        errors: list[BaseException] = []

        def initialize(_login: str, _password: str) -> None:
            init_calls.append("init")
            time.sleep(1)
            self._mark_ready("tenant_concurrent")

        def job() -> None:
            try:
                self._bootstrap("tenant_concurrent", initialize)
            except BaseException as exc:  # noqa: BLE001  # reported below
                errors.append(exc)

        threads = [threading.Thread(target=job) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual(init_calls, ["init"])

    def test_repeat_on_ready_database_does_nothing(self):
        dbname = "tenant_concurrent"
        connection = self._connect(dbname)
        with connection.cursor() as cursor:
            state, _reason = detect_db_state(cursor)
        connection.close()
        if state is DbState.EMPTY:
            self._mark_ready(dbname)
        init_calls: list[str] = []
        environ = self._environ()
        environ.pop(constants.ODPM_DB_ADMIN_PASSWORD_ENV, None)
        factory_calls = self._bootstrap(
            dbname, lambda *_args: init_calls.append("init"), environ=environ
        )
        self.assertEqual(init_calls, [])
        self.assertEqual(factory_calls, [])

    def test_no_create_database_attempted(self):
        """The role cannot create databases; the pod path must not need it."""
        import psycopg2  # type: ignore  # noqa: PLC0415  # optional

        connection = self._connect("tenant_empty")
        with connection.cursor() as cursor:
            with self.assertRaises(psycopg2.Error):
                cursor.execute("CREATE DATABASE should_fail")
        connection.close()


if __name__ == "__main__":
    unittest.main()
