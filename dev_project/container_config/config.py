"""Typed, versioned container runtime configuration."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .. import constants
from .database_context import DatabaseContainerContext
from ..debugger.env_parsing import parse_debugger_backend
from ..debugger.user_env import (
    resolve_debugger_backend_id,
    resolve_debugger_connect_host,
    resolve_debugger_port,
    resolve_debugger_suspend,
)
from ..inside_docker_app.exceptions import ConfigValidationError, ContainerError
from .schema import CONTAINER_CONFIG_SCHEMA_VERSION, validate_container_config_dict


def _normalize_legacy_container_config(raw: dict) -> dict:
    """Apply v0 defaults, then validate against the v1 contract."""
    data = dict(raw)

    schema_version = data.get("schema_version")
    if schema_version is None:
        schema_version = CONTAINER_CONFIG_SCHEMA_VERSION
    else:
        schema_version = int(schema_version)
    data["schema_version"] = schema_version

    if "run_mode" not in data:
        data["run_mode"] = constants.RUN_MODE_ODOO

    if not data.get("venv_mode"):
        if data.get("odpm_scenario") in constants.IMAGE_SCENARIOS:
            data["venv_mode"] = constants.VENV_MODE_BAKED
        else:
            data["venv_mode"] = constants.VENV_MODE_FRESH

    if not data.get("odpm_scenario"):
        data["odpm_scenario"] = constants.DEFAULT_ODPM_SCENARIO

    data.setdefault("odoo_config_data", {})
    data.setdefault("arguments", {})
    data.setdefault("requirements_txt", [])
    data.setdefault("sql_queries", [])
    data.setdefault("modules_to_update", [])
    data.setdefault("docker_dirs_with_addons", [])
    data.setdefault("platform_name", constants.PLATFORM_NAME)

    if data.get("db_manager_password") is None:
        data["db_manager_password"] = ""

    validate_container_config_dict(data)
    return data


@dataclass
class DebuggerSettings:
    backend: str
    port: int
    connect_host: str
    suspend_on_connect: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "port": self.port,
            "connect_host": self.connect_host,
            "suspend_on_connect": self.suspend_on_connect,
        }

    @classmethod
    def from_dict(cls, raw: dict | None) -> DebuggerSettings | None:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise ConfigValidationError("debugger must be an object")
        backend = parse_debugger_backend(str(raw.get("backend", "")))
        port_raw = raw.get("port")
        if not isinstance(port_raw, int) or isinstance(port_raw, bool):
            raise ConfigValidationError("debugger.port must be an integer")
        connect_host = str(raw.get("connect_host", "")).strip()
        if not connect_host:
            raise ConfigValidationError("debugger.connect_host must be a non-empty string")
        suspend_raw = raw.get("suspend_on_connect", False)
        if not isinstance(suspend_raw, bool):
            raise ConfigValidationError("debugger.suspend_on_connect must be a boolean")
        return cls(
            backend=backend,
            port=port_raw,
            connect_host=connect_host,
            suspend_on_connect=suspend_raw,
        )


@dataclass
class DbCreationConfig:
    db_lang: str
    db_country_code: str | bool | None
    create_demo: bool
    db_default_admin_login: str
    db_default_admin_password: str

    @classmethod
    def from_dict(cls, raw: dict | None) -> DbCreationConfig:
        if not isinstance(raw, dict):
            raise ConfigValidationError("db_creation_data must be an object")
        return cls(
            db_lang=str(raw.get("db_lang", constants.DEFAULT_DB_CREATION_DATA_DB_LANG)),
            db_country_code=raw.get(
                "db_country_code", constants.DEFAULT_DB_CREATION_DATA_DB_COUNTRY_CODE
            ),
            create_demo=bool(
                raw.get("create_demo", constants.DEFAULT_DB_CREATION_DATA_CREATE_DEMO)
            ),
            db_default_admin_login=str(
                raw.get(
                    "db_default_admin_login",
                    constants.DEFAULT_DB_CREATION_DATA_DB_DEFAULT_ADMIN_LOGIN,
                )
            ),
            db_default_admin_password=str(
                raw.get(
                    "db_default_admin_password",
                    constants.DEFAULT_DB_CREATION_DATA_DB_DEFAULT_ADMIN_PASSWORD,
                )
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContainerConfig:
    schema_version: int
    docker_odoo_dir: str
    odoo_config_data: dict
    docker_path_odoo_conf: str
    arguments: dict
    db_creation_data: DbCreationConfig
    db_manager_password: str
    docker_venv_dir: str
    docker_project_dir: str
    requirements_txt: list[str]
    odoo_version: str
    python_version: str
    venv_lock_hash: str
    platform_name: str
    arch: str
    sql_queries: list
    modules_to_update: list
    docker_dirs_with_addons: list
    odpm_scenario: str
    venv_mode: str
    run_mode: str
    debugger: DebuggerSettings | None = None
    database: DatabaseContainerContext | None = None
    # ``options`` keys set by the project manifest; cluster mode defaults skip them.
    odoo_conf_manifest_keys: list[str] = field(default_factory=list)

    @classmethod
    def from_odpm_config(cls, config: Any) -> ContainerConfig:
        from ..config.payload import compute_venv_lock_hash  # noqa: PLC0415  # cycle
        from ..config.transforms.modules import modules_csv_for_update_list  # noqa: PLC0415  # cycle

        run_mode = config.runtime.container_run_mode
        debugger = cls._debugger_settings_from_host(config)
        database = None
        if config.policy.mount_runtime_config_from_host():
            database = DatabaseContainerContext.from_host_config(config)
        update_csv = modules_csv_for_update_list(
            getattr(config.arguments, "u", None),
            config.user_settings.update_modules,
        )
        built = cls(
            schema_version=CONTAINER_CONFIG_SCHEMA_VERSION,
            docker_odoo_dir=config.docker_layout.docker_odoo_dir,
            odoo_config_data=config.docker_layout.odoo_config_data,
            docker_path_odoo_conf=config.docker_layout.docker_path_odoo_conf,
            arguments=vars(config.arguments),
            db_creation_data=DbCreationConfig.from_dict(
                config.user_settings.db_creation_data
            ),
            db_manager_password=config.user_settings.db_manager_password or "",
            docker_venv_dir=config.docker_layout.docker_venv_dir,
            docker_project_dir=config.docker_layout.docker_project_dir,
            requirements_txt=list(config.project_settings.requirements_txt),
            odoo_version=str(config.project_settings.odoo_version),
            python_version=str(config.project_settings.python_version),
            venv_lock_hash=compute_venv_lock_hash(config),
            platform_name=config.project_settings.platform_name,
            arch=config.project_settings.arch,
            sql_queries=list(config.user_settings.sql_queries),
            modules_to_update=update_csv.split(",") if update_csv else [],
            docker_dirs_with_addons=list(
                config.docker_layout.docker_dirs_with_addons
            ),
            odpm_scenario=config.user_env.odpm_scenario,
            venv_mode=config.policy.venv_mode,
            run_mode=run_mode,
            debugger=debugger,
            database=database,
            odoo_conf_manifest_keys=list(
                config.docker_layout.odoo_conf_manifest_keys
            ),
        )
        if config.policy.is_cluster():
            built.strip_baked_secrets()
        return built

    def strip_baked_secrets(self) -> None:
        """Cluster image carries no passwords; the pod passes them via env or files."""
        self.db_manager_password = ""
        self.db_creation_data.db_default_admin_password = ""
        options = self.odoo_config_data.get("options")
        if isinstance(options, dict):
            cleaned = {**options, "db_password": ""}
            cleaned.pop("admin_passwd", None)
            self.odoo_config_data = {**self.odoo_config_data, "options": cleaned}

    @staticmethod
    def _debugger_settings_from_host(config: Any) -> DebuggerSettings | None:
        if not config.policy.install_debugpy:
            return None
        user_env = config.user_env
        return DebuggerSettings(
            backend=resolve_debugger_backend_id(user_env),
            port=resolve_debugger_port(user_env),
            connect_host=resolve_debugger_connect_host(user_env),
            suspend_on_connect=resolve_debugger_suspend(user_env),
        )

    @classmethod
    def from_dict(cls, raw: dict) -> ContainerConfig:
        if not isinstance(raw, dict):
            raise ConfigValidationError("Container config must be a JSON object")

        data = _normalize_legacy_container_config(raw)

        return cls(
            schema_version=data["schema_version"],
            docker_odoo_dir=str(data["docker_odoo_dir"]),
            odoo_config_data=dict(data.get("odoo_config_data") or {}),
            docker_path_odoo_conf=str(data["docker_path_odoo_conf"]),
            arguments=dict(data.get("arguments") or {}),
            db_creation_data=DbCreationConfig.from_dict(data.get("db_creation_data")),
            db_manager_password=str(data.get("db_manager_password") or ""),
            docker_venv_dir=str(data["docker_venv_dir"]),
            docker_project_dir=str(data["docker_project_dir"]),
            requirements_txt=list(data.get("requirements_txt") or []),
            odoo_version=str(data["odoo_version"]),
            python_version=str(data["python_version"]),
            venv_lock_hash=str(data["venv_lock_hash"]),
            platform_name=str(data.get("platform_name") or constants.PLATFORM_NAME),
            arch=str(data["arch"]),
            sql_queries=list(data.get("sql_queries") or []),
            modules_to_update=list(data.get("modules_to_update") or []),
            docker_dirs_with_addons=list(data.get("docker_dirs_with_addons") or []),
            odpm_scenario=str(data["odpm_scenario"]),
            venv_mode=str(data["venv_mode"]),
            run_mode=str(data["run_mode"]),
            debugger=DebuggerSettings.from_dict(data.get("debugger")),
            database=(
                DatabaseContainerContext.from_dict(data["database"])
                if isinstance(data.get("database"), dict)
                else None
            ),
            odoo_conf_manifest_keys=list(data.get("odoo_conf_manifest_keys") or []),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["db_creation_data"] = self.db_creation_data.to_dict()
        if self.debugger is None:
            payload.pop("debugger", None)
        else:
            payload["debugger"] = self.debugger.to_dict()
        if self.database is None:
            payload.pop("database", None)
        else:
            payload["database"] = self.database.to_dict()
        return payload

    def to_json_bytes(self) -> bytes:
        return (
            json.dumps(self.to_dict(), ensure_ascii=False, indent=4) + "\n"
        ).encode("utf-8")


def load_container_config_from_path(path: str) -> ContainerConfig:
    return ContainerConfig.from_dict(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


def load_container_config_from_env() -> ContainerConfig:
    config_path = os.environ.get(
        constants.ODPM_CONFIG_PATH_ENV,
        constants.ODPM_RUNTIME_CONFIG_CONTAINER_PATH,
    )
    if not os.path.isfile(config_path):
        raise ContainerError(
            "Missing container config file: "
            f"{config_path} (set {constants.ODPM_CONFIG_PATH_ENV} or mount runtime config)"
        )
    return load_container_config_from_path(config_path)
