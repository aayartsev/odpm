"""Parse checker CLI flags and run post-bootstrap Odoo operations."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from ... import constants
from ...container_config import ContainerConfig
from ...translations import _
from ..cluster_runtime import ClusterStart
from ..exceptions import ClusterConfigError, ContainerError
from ..params import (
    DB_BACKUP_PARAM,
    DB_DROP_PARAM,
    DB_RESTORE_PARAM,
    D_PARAM,
    EXPORT_PO_FILES,
    GET_DB_LIST_PARAM,
    SET_ADMIN_PASS_PARAM,
    SQL_EXECUTE_PARAM,
)
from .admin_ops import OdooAdminOps
from .db_ops import OdooDbOps
from .i18n_ops import OdooI18nOps
from .pg_params import PgConnectionParams, pg_wait_timeout, resolve_pg_params
from .postgres_waiter import PostgresWaiter
from ...database.record import record_last_run_from_container
from .runtime import LoadedOdooRuntime
from .sql_runner import OdooSqlRunner

_MSG_CLUSTER_DB_NAME_MISSING = _(
    "Tenant database name is not set: pass -d <name> or PGDATABASE to the pod"
)
_MSG_SHARED_POSTGRES_DENIED = _(
    "PostgreSQL role {USER} has no permission to connect to database postgres; "
    "instance mode shared needs it"
)
_MSG_SHARED_POSTGRES_MISSING = _(
    "PostgreSQL service database postgres does not exist; instance mode shared needs it"
)


def _arg_key(param: str) -> str:
    return param.replace("-", "_").strip("_")


@dataclass(frozen=True)
class CheckerCliFlags:
    drop_db_name: str | bool
    get_db_list: str | bool
    db_name: str | bool
    db_restore_file_path: str | bool
    db_backup: str | bool
    set_admin_pass: str | bool
    sql_execute: str | bool
    export_po_files_lang: str | bool


def checker_cli_flags(args_dict: dict) -> CheckerCliFlags:
    return CheckerCliFlags(
        drop_db_name=args_dict.get(_arg_key(DB_DROP_PARAM), False),
        get_db_list=args_dict.get(_arg_key(GET_DB_LIST_PARAM), False),
        db_name=args_dict.get(_arg_key(D_PARAM), False),
        db_restore_file_path=args_dict.get(
            _arg_key(DB_RESTORE_PARAM), False
        ),
        db_backup=args_dict.get(_arg_key(DB_BACKUP_PARAM), False),
        set_admin_pass=args_dict.get(_arg_key(SET_ADMIN_PASS_PARAM), False),
        sql_execute=args_dict.get(_arg_key(SQL_EXECUTE_PARAM), False),
        export_po_files_lang=args_dict.get(
            _arg_key(EXPORT_PO_FILES), False
        ),
    )


def is_cluster_config(config: ContainerConfig) -> bool:
    return config.odpm_scenario == constants.CLUSTER_SCENARIO


def wait_for_postgres(
    config: ContainerConfig,
    db_name: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    cluster_start: ClusterStart | None = None,
) -> PgConnectionParams:
    """Wait for PostgreSQL using the values Odoo will connect with.

    Cluster ``single``: only the tenant database is checked (no ``postgres``
    login) and it must already exist. Cluster ``shared``: login to
    ``postgres``; with ``bootstrap_only`` the tenant database too. Other
    scenarios check ``postgres`` first, then the database if it exists.
    """
    env = os.environ if environ is None else environ
    if cluster_start is not None:
        params = cluster_start.pg_params
    else:
        params = resolve_pg_params(config.odoo_config_data.get("options") or {}, env)
    postgres_waiter = PostgresWaiter(
        host=params.host.value,
        port=params.port_number,
        timeout=pg_wait_timeout(env),
        check_interval=1,
    )
    user = params.user.value
    password = params.password.value
    try:
        if not params.is_unix_socket:
            postgres_waiter.wait_for_postgres()
        if is_cluster_config(config):
            shared = cluster_start is not None and cluster_start.is_shared
            if shared:
                postgres_waiter.verify_postgres_credentials(
                    dbname=constants.POSTGRES_SERVICE_DB,
                    user=user,
                    password=password,
                    missing_message=_MSG_SHARED_POSTGRES_MISSING,
                    denied_message=_MSG_SHARED_POSTGRES_DENIED.format(USER=user or ""),
                )
            if not shared or cluster_start.is_bootstrap_only:
                if not db_name:
                    raise ClusterConfigError(_MSG_CLUSTER_DB_NAME_MISSING)
                postgres_waiter.verify_postgres_credentials(
                    dbname=db_name, user=user, password=password
                )
        else:
            postgres_waiter.verify_postgres_credentials(
                dbname="postgres", user=user, password=password
            )
            if db_name and db_name != "postgres":
                postgres_waiter.verify_postgres_credentials(
                    dbname=db_name,
                    user=user,
                    password=password,
                    allow_missing=True,
                )
    except ClusterConfigError:
        raise
    except ContainerError as exc:
        raise type(exc)(
            f"{exc} [{params.describe()}]", exit_code=exc.exit_code
        ) from exc
    record_last_run_from_container(config)
    return params


def run_checker_operations(
    config: ContainerConfig,
    flags: CheckerCliFlags,
    runtime: LoadedOdooRuntime,
    *,
    db_ops: OdooDbOps,
    admin_ops: OdooAdminOps,
    sql_runner: OdooSqlRunner,
    i18n_ops: OdooI18nOps,
) -> None:
    if not (flags.get_db_list or flags.db_name):
        return

    with runtime.environment_manage():
        if flags.get_db_list:
            db_ops.get_list_of_databases()
        if flags.db_backup and flags.db_name:
            db_ops.backup_database(flags.db_name, flags.db_backup)
        if flags.drop_db_name:
            db_ops.drop_database(flags.drop_db_name, flags.db_name)
        if flags.db_restore_file_path and flags.db_name:
            db_ops.restore_database(flags.db_name, flags.db_restore_file_path)
        if flags.db_name:
            db_ops.ensure_database_exists(flags.db_name)
        if flags.set_admin_pass and flags.db_name:
            admin_ops.set_admin_password(
                flags.db_name,
                admin_login=config.db_creation_data.db_default_admin_login,
                admin_password=config.db_creation_data.db_default_admin_password,
            )
        if flags.sql_execute and config.sql_queries and flags.db_name:
            sql_runner.execute_queries(flags.db_name, config.sql_queries)
        if flags.export_po_files_lang:
            i18n_ops.export_po_files(
                flags.db_name,
                flags.export_po_files_lang,
                config.modules_to_update,
                config.docker_dirs_with_addons or (),
            )
