"""Cluster pod database start: lock, state check, in-place init, modules (ADR-031).

The pod never runs CREATE DATABASE: the tenant database is created by the
platform. An empty database gets ``base`` installed under an advisory lock; a
half-initialized one stops the pod with a dedicated exit code. The
``bootstrap_only`` job then installs and updates the requested modules under
the same lock.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from ... import constants
from ...logging import get_module_logger
from ...translations import _
from ..cluster_runtime import tenant_admin_credentials
from ..exceptions import (
    ClusterConfigError,
    ContainerError,
    ModulesError,
    PostgresError,
    TenantDatabaseError,
)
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
_MSG_MODULES_INSTALLED = _(
    "Tenant database {DBNAME}: installed modules {NAMES} in {SECONDS:.1f}s"
)
_MSG_MODULES_ALREADY_INSTALLED = _(
    "Tenant database {DBNAME}: modules to install are already installed: {NAMES}"
)
_MSG_MODULES_UPDATED = _(
    "Tenant database {DBNAME}: updated modules {NAMES} in {SECONDS:.1f}s"
)
_MSG_MODULES_UPDATE_SKIPPED_FRESH = _(
    "Tenant database {DBNAME}: update skipped, every module was installed by this job"
)
_MSG_MODULES_UPDATE_SKIPPED_EMPTY = _(
    "Tenant database {DBNAME}: update skipped, no installed modules in the list"
)
_MSG_MODULES_NOT_INSTALLED = _(
    "Tenant database {DBNAME}: modules to update are not installed, skipped: {NAMES}"
)
_MSG_MODULES_FAILED = _(
    "Tenant database {DBNAME}: {STEP} did not complete ({REASON}); some modules "
    "may be installed already, see the log above"
)
_MSG_MODULES_CONNECTION_LOST = _(
    "Tenant database {DBNAME}: {STEP} interrupted by a PostgreSQL error "
    "({REASON}); retry the job"
)
_MSG_MODULES_DISK_FULL = _(
    "Tenant database {DBNAME}: {STEP} stopped, PostgreSQL is out of disk space "
    "({REASON})"
)
_STEP_INSTALL = "install"
_STEP_UPDATE = "update"
_ALL_MODULES_LABEL = "all"

# psycopg2 class names: OperationalError covers lost connections, deadlocks
# (TransactionRollbackError), statement and lock timeouts; DiskFull is one too
# but retrying will not free space.
_RETRYABLE_ERROR_NAMES = frozenset({"OperationalError", "InterfaceError"})
_DISK_FULL_ERROR_NAME = "DiskFull"


class ModuleOperations(Protocol):
    def installed_modules(self) -> set[str]: ...

    def install(self, names: Sequence[str]) -> None: ...

    def upgrade(self, names: Sequence[str] | None) -> None: ...


@dataclass(frozen=True)
class ModuleRequest:
    """Modules to install and update in a ``bootstrap_only`` job."""

    init_modules: tuple[str, ...] = ()
    update_modules: tuple[str, ...] = ()
    update_all: bool = False

    def __bool__(self) -> bool:
        return bool(self.init_modules or self.update_modules or self.update_all)


def _exception_chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _class_names(exc: BaseException) -> set[str]:
    return {cls.__name__ for cls in type(exc).__mro__}


def module_failure_exit_code(exc: BaseException) -> int:
    """10 when PostgreSQL failed under the job (retry helps), 1 for a full disk, else 15."""
    for item in _exception_chain(exc):
        names = _class_names(item)
        if _DISK_FULL_ERROR_NAME in names:
            return constants.EXIT_UNEXPECTED
        if names & _RETRYABLE_ERROR_NAMES:
            return constants.EXIT_POSTGRES_UNAVAILABLE
    return constants.EXIT_MODULES_FAILED


def _module_step_error(db_name: str, step: str, exc: Exception) -> ContainerError:
    exit_code = module_failure_exit_code(exc)
    if exit_code == constants.EXIT_POSTGRES_UNAVAILABLE:
        return PostgresError(
            _MSG_MODULES_CONNECTION_LOST.format(DBNAME=db_name, STEP=step, REASON=exc),
            exit_code=exit_code,
        )
    if exit_code == constants.EXIT_UNEXPECTED:
        return ContainerError(
            _MSG_MODULES_DISK_FULL.format(DBNAME=db_name, STEP=step, REASON=exc),
            exit_code=exit_code,
        )
    return ModulesError(
        _MSG_MODULES_FAILED.format(DBNAME=db_name, STEP=step, REASON=exc)
    )


def _run_step(db_name: str, step: str, action: Callable[[], Any]) -> float:
    started = time.monotonic()
    try:
        action()
    except ContainerError:
        raise
    except Exception as exc:
        raise _module_step_error(db_name, step, exc) from exc
    return time.monotonic() - started


def apply_module_request(
    db_name: str,
    request: ModuleRequest,
    operations: ModuleOperations,
    *,
    fresh_database: bool,
) -> None:
    """Install missing ``init_modules``, then update; called under the init lock.

    Everything in a database initialized by this run was installed by it, so
    the update step is skipped for a *fresh_database*.
    """
    try:
        installed = operations.installed_modules()
    except ContainerError:
        raise
    except Exception as exc:
        raise _module_step_error(db_name, _STEP_INSTALL, exc) from exc

    to_install = [name for name in request.init_modules if name not in installed]
    if to_install:
        seconds = _run_step(
            db_name, _STEP_INSTALL, lambda: operations.install(to_install)
        )
        _logger.info(
            _MSG_MODULES_INSTALLED.format(
                DBNAME=db_name, NAMES=", ".join(to_install), SECONDS=seconds
            )
        )
    elif request.init_modules:
        _logger.info(
            _MSG_MODULES_ALREADY_INSTALLED.format(
                DBNAME=db_name, NAMES=", ".join(request.init_modules)
            )
        )

    if not (request.update_modules or request.update_all):
        return
    if fresh_database:
        _logger.info(_MSG_MODULES_UPDATE_SKIPPED_FRESH.format(DBNAME=db_name))
        return
    if request.update_all:
        seconds = _run_step(db_name, _STEP_UPDATE, lambda: operations.upgrade(None))
        _logger.info(
            _MSG_MODULES_UPDATED.format(
                DBNAME=db_name, NAMES=_ALL_MODULES_LABEL, SECONDS=seconds
            )
        )
        return
    candidates = [name for name in request.update_modules if name not in to_install]
    not_installed = [name for name in candidates if name not in installed]
    if not_installed:
        _logger.warning(
            _MSG_MODULES_NOT_INSTALLED.format(
                DBNAME=db_name, NAMES=", ".join(not_installed)
            )
        )
    to_update = [name for name in candidates if name in installed]
    if not to_update:
        _logger.info(_MSG_MODULES_UPDATE_SKIPPED_EMPTY.format(DBNAME=db_name))
        return
    seconds = _run_step(db_name, _STEP_UPDATE, lambda: operations.upgrade(to_update))
    _logger.info(
        _MSG_MODULES_UPDATED.format(
            DBNAME=db_name, NAMES=", ".join(to_update), SECONDS=seconds
        )
    )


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
    modules: ModuleRequest | None = None,
    module_operations: Callable[[], ModuleOperations] | None = None,
) -> DbState:
    """Bring the tenant database to READY, then apply *modules*, or raise.

    *initialize* receives ``(admin_login, admin_password)`` and must install
    ``base`` into the existing database; it is only called for EMPTY.
    *module_operations* builds the ORM access once the database is READY.
    """
    timeout = lock_timeout(environ)
    connection = connect(dbname=db_name, **params.connect_kwargs())
    with DbInitLock(connection, db_name, timeout=timeout):
        initialized = _ensure_ready(
            connection,
            db_name,
            environ=environ,
            default_admin_login=default_admin_login,
            initialize=initialize,
        )
        if modules and module_operations is not None:
            apply_module_request(
                db_name,
                modules,
                module_operations(),
                fresh_database=initialized,
            )
        return DbState.READY


def lock_timeout(environ: Mapping[str, str]) -> int:
    return positive_int_from_env(
        environ,
        constants.ODPM_DB_INIT_LOCK_TIMEOUT_ENV,
        constants.DEFAULT_DB_INIT_LOCK_TIMEOUT,
    )


def _ensure_ready(
    connection: Any,
    db_name: str,
    *,
    environ: Mapping[str, str],
    default_admin_login: str,
    initialize: Callable[[str, str], None],
) -> bool:
    """Leave the database READY; True when this call initialized it."""
    state, reason = _read_state(connection)
    _logger.info(_MSG_STATE.format(DBNAME=db_name, STATE=state.value, REASON=reason))
    if state is DbState.READY:
        return False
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
    return True
