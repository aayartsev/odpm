"""Tenant database state and the init lock for cluster pods (ADR-031)."""

from __future__ import annotations

import enum
import time
from collections.abc import Callable
from typing import Any

from ... import constants
from ...logging import get_module_logger
from ...translations import _
from ..exceptions import PostgresError

_logger = get_module_logger(__name__)

_LOCK_KEY_PREFIX = "odpm-db-init:"

_MSG_LOCK_TIMEOUT = _(
    "Could not acquire the database init lock for {DBNAME} within {SECONDS}s "
    "(another pod may still be initializing it)"
)
_MSG_LOCK_WAIT = _("Database {DBNAME} is being initialized by another pod; waiting")


class DbState(enum.Enum):
    EMPTY = "empty"
    READY = "ready"
    PARTIAL = "partial"


def detect_db_state(cursor: Any) -> tuple[DbState, str]:
    """Classify an existing database; returns the state and a short reason."""
    cursor.execute("SELECT to_regclass('public.ir_module_module') IS NOT NULL")
    has_modules_table = bool(cursor.fetchone()[0])
    if has_modules_table:
        cursor.execute("SELECT state FROM ir_module_module WHERE name = 'base'")
        row = cursor.fetchone()
        if row and row[0] == "installed":
            return DbState.READY, "base installed"
        state = row[0] if row else "missing"
        return DbState.PARTIAL, f"module base is {state!r}"
    cursor.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
    )
    tables = int(cursor.fetchone()[0])
    if tables == 0:
        return DbState.EMPTY, "no tables"
    return DbState.PARTIAL, f"{tables} table(s) without ir_module_module"


class DbInitLock:
    """Session-level advisory lock on a dedicated connection to the tenant DB.

    Polls ``pg_try_advisory_lock`` so the wait is bounded; the lock is released
    when the connection closes, including when the process is killed.
    """

    def __init__(
        self,
        connection: Any,
        db_name: str,
        *,
        timeout: int,
        poll_interval: float = constants.DB_INIT_LOCK_POLL_INTERVAL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.connection = connection
        self.db_name = db_name
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._sleep = sleep
        self._clock = clock
        self._held = False

    @property
    def key(self) -> str:
        return f"{_LOCK_KEY_PREFIX}{self.db_name}"

    def acquire(self) -> None:
        started = self._clock()
        announced = False
        while True:
            with self.connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (self.key,))
                if cursor.fetchone()[0]:
                    self._held = True
                    return
            if self._clock() - started >= self.timeout:
                self.connection.close()
                raise PostgresError(
                    _MSG_LOCK_TIMEOUT.format(DBNAME=self.db_name, SECONDS=self.timeout),
                    exit_code=constants.EXIT_POSTGRES_UNAVAILABLE,
                )
            if not announced:
                _logger.info(_MSG_LOCK_WAIT.format(DBNAME=self.db_name))
                announced = True
            self._sleep(self.poll_interval)

    def release(self) -> None:
        if self._held:
            with self.connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(hashtext(%s))", (self.key,))
            self._held = False
        self.connection.close()

    def __enter__(self) -> DbInitLock:
        self.acquire()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()
