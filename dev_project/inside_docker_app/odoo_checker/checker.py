"""Thin orchestrator: postgres wait → Odoo runtime → dispatch CLI operations."""

from __future__ import annotations

import os

from ...container_config import ContainerConfig
from ...logging import get_module_logger
from ..cluster_runtime import ClusterStart, master_password
from .admin_ops import OdooAdminOps, encrypt_odoo_password
from .cluster_init import ModuleRequest, lock_timeout, prepare_tenant_database
from .db_ops import DbCreationParams, OdooDbOps
from .dispatch import (
    checker_cli_flags,
    is_cluster_config,
    run_checker_operations,
    wait_for_postgres,
)
from .i18n_ops import OdooI18nOps
from .module_ops import OdooModuleOps
from .runtime import apply_odoo_config, load_odoo_runtime
from .sql_runner import OdooSqlRunner

_logger = get_module_logger(__name__)


def _db_creation_params(config: ContainerConfig, **overrides: object) -> DbCreationParams:
    values = {
        "create_demo": config.db_creation_data.create_demo,
        "db_lang": config.db_creation_data.db_lang,
        "db_default_admin_password": config.db_creation_data.db_default_admin_password,
        "db_default_admin_login": config.db_creation_data.db_default_admin_login,
        "db_country_code": config.db_creation_data.db_country_code,
    }
    values.update(overrides)
    return DbCreationParams(**values)


class OdooChecker:
    def __init__(
        self, config: ContainerConfig, *, cluster_start: ClusterStart | None = None
    ):
        _logger.info("Start Odoo Checker")
        cluster = is_cluster_config(config)
        flags = checker_cli_flags(config.arguments)
        wait_db = flags.db_name if isinstance(flags.db_name, str) and flags.db_name else None
        pg_params = wait_for_postgres(
            config, db_name=wait_db, cluster_start=cluster_start
        )

        from passlib.hash import pbkdf2_sha512  # type: ignore  # noqa: PLC0415  # optional
        import passlib  # type: ignore  # noqa: PLC0415  # optional

        runtime = load_odoo_runtime(
            platform_name=config.platform_name,
            odoo_dir=config.docker_odoo_dir,
        )
        if cluster:
            config.db_manager_password = master_password(
                os.environ,
                warn_random=not (cluster_start and cluster_start.is_bootstrap_only),
            )
        if config.db_manager_password:
            config.odoo_config_data["options"]["admin_passwd"] = encrypt_odoo_password(
                config.db_manager_password,
                int_odoo_version=runtime.int_odoo_version,
                pbkdf2_sha512=pbkdf2_sha512,
                passlib=passlib,
            )
        apply_odoo_config(
            runtime,
            odoo_config_data=config.odoo_config_data,
            docker_path_odoo_conf=config.docker_path_odoo_conf,
            force_list_db=not cluster,
        )

        if cluster:
            if cluster_start is not None and cluster_start.is_shared and (
                not cluster_start.is_bootstrap_only
            ):
                return
            assert wait_db is not None  # wait_for_postgres rejects a missing name

            def initialize(login: str, password: str) -> None:
                db_ops = OdooDbOps(
                    runtime.odoo,
                    odoo_dir=config.docker_odoo_dir,
                    creation=_db_creation_params(
                        config,
                        db_default_admin_login=login,
                        db_default_admin_password=password,
                    ),
                    int_odoo_version=runtime.int_odoo_version,
                )
                with runtime.environment_manage():
                    db_ops.initialize_existing_database(wait_db)

            modules = ModuleRequest()
            if cluster_start is not None and cluster_start.is_bootstrap_only:
                modules = ModuleRequest(
                    init_modules=cluster_start.init_modules,
                    update_modules=cluster_start.update_modules,
                    update_all=cluster_start.update_all,
                )

            def module_operations() -> OdooModuleOps:
                return OdooModuleOps(
                    runtime.odoo, wait_db, lock_timeout=lock_timeout(os.environ)
                )

            with runtime.environment_manage():
                prepare_tenant_database(
                    wait_db,
                    pg_params,
                    environ=os.environ,
                    default_admin_login=config.db_creation_data.db_default_admin_login,
                    initialize=initialize,
                    modules=modules,
                    module_operations=module_operations,
                )
            return

        run_checker_operations(
            config,
            flags,
            runtime,
            db_ops=OdooDbOps(
                runtime.odoo,
                odoo_dir=config.docker_odoo_dir,
                creation=_db_creation_params(config),
                int_odoo_version=runtime.int_odoo_version,
            ),
            admin_ops=OdooAdminOps(
                runtime.odoo,
                int_odoo_version=runtime.int_odoo_version,
                odoo_version_info=runtime.odoo_version_info,
                pbkdf2_sha512=pbkdf2_sha512,
                passlib=passlib,
            ),
            sql_runner=OdooSqlRunner(runtime.odoo),
            i18n_ops=OdooI18nOps(
                runtime.odoo, int_odoo_version=runtime.int_odoo_version
            ),
        )
