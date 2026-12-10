"""Cluster pod database start: lock, state check, in-place init (ADR-031).

The pod never runs CREATE DATABASE: the tenant database is created by the
platform. An empty database gets ``base`` installed under an advisory lock; a
half-initialized one stops the pod with a dedicated exit code.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ... import constants
from ...logging import get_module_logger
from ...translations import _
from ..cluster_runtime import tenant_admin_credentials
from ..exceptions import ClusterConfigError, TenantDatabaseError
from .db_state import DbInitLock, DbState, detect_db_state
from .pg_params import PgConnectionParams, positive_int_from_env

_logger = get_module_logger(__name__)

_MSG_PARTIAL = _(
    "Tenant database {DBNAME} is partially initialized ({REASON}); "
    "restore it or recreate it empty, then restart the pod"
)
_MSG_INIT_FAILED = _(
    "Initialization of tenant database {DBNAME} did not complete ({REASON}); "
    "see the log above, then recreate the database empty"
)
_MSG_ADMIN_PASSWORD_MISSING = _(
    "Tenant database {DBNAME} is empty and {ENV} is not set; "
    "the administrator password is required to initialize it"
)
_MSG_STATE = _("Tenant database {DBNAME}: {STATE} ({REASON})")


def _default_connect(**kwargs: Any) -> Any:
    import psycopg2  # type: ignore  # noqa: PLC0415  # optional

    connection = psycopg2.connect(**kwargs)
    connection.autocommit = True
    return connection


def _read_state(connection: Any) -> tuple[DbState, str]:
    with connection.cursor() as cursor:
        return detect_db_state(cursor)


def prepare_tenant_database(
    db_name: str,
    params: PgConnectionParams,
    *,
    environ: Mapping[str, str],
    default_admin_login: str,
    initialize: Callable[[str, str], None],
    connect: Callable[..., Any] = _default_connect,
) -> DbState:
    """Bring the tenant database to READY or raise.

    *initialize* receives ``(admin_login, admin_password)`` and must install
    ``base`` into the existing database; it is only called for EMPTY.
    """
    timeout = positive_int_from_env(
        environ,
        constants.ODPM_DB_INIT_LOCK_TIMEOUT_ENV,
        constants.DEFAULT_DB_INIT_LOCK_TIMEOUT,
    )
    connection = connect(dbname=db_name, **params.connect_kwargs())
    with DbInitLock(connection, db_name, timeout=timeout):
        state, reason = _read_state(connection)
        _logger.info(_MSG_STATE.format(DBNAME=db_name, STATE=state.value, REASON=reason))
        if state is DbState.READY:
            return state
        if state is DbState.PARTIAL:
            raise TenantDatabaseError(
                _MSG_PARTIAL.format(DBNAME=db_name, REASON=reason),
                exit_code=constants.EXIT_TENANT_DB_PARTIAL,
            )
        login, password = tenant_admin_credentials(
            environ, default_login=default_admin_login
        )
        if not password:
            raise ClusterConfigError(
                _MSG_ADMIN_PASSWORD_MISSING.format(
                    DBNAME=db_name, ENV=constants.ODPM_DB_ADMIN_PASSWORD_ENV
                )
            )
        try:
            initialize(login, password)
        except Exception as exc:
            raise TenantDatabaseError(
                _MSG_INIT_FAILED.format(DBNAME=db_name, REASON=exc),
                exit_code=constants.EXIT_TENANT_DB_PARTIAL,
            ) from exc
        state, reason = _read_state(connection)
        if state is not DbState.READY:
            raise TenantDatabaseError(
                _MSG_INIT_FAILED.format(DBNAME=db_name, REASON=reason),
                exit_code=constants.EXIT_TENANT_DB_PARTIAL,
            )
        return state
