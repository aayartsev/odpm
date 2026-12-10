"""Cluster pod start: secrets from env/files, tenant DB name, runtime odoo.conf (ADR-031)."""

from __future__ import annotations

import configparser
import glob
import os
import secrets
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

from .. import constants
from ..container_config import ContainerConfig
from ..logging import get_module_logger
from ..odoo_conf_keys import frozen_keys_for_scenario
from ..translations import _
from .exceptions import ClusterConfigError
from .odoo_argv import database_name_from_odoo_argv, replace_config_arg
from .params import (
    DB_BACKUP_PARAM,
    DB_DROP_PARAM,
    DB_RESTORE_PARAM,
    EXPORT_PO_FILES,
    GET_DB_LIST_PARAM,
    SET_ADMIN_PASS_PARAM,
    SQL_EXECUTE_PARAM,
)

_logger = get_module_logger(__name__)

_DB_CONNECTION_KEYS = ("db_host", "db_port", "db_user", "db_password")
_SECRET_KEY_MARKERS = ("password", "passwd", "secret", "token")
# Odoo 20+ connects to ``db_system`` (default ``postgres``) at start, for cron
# and for the bus; the tenant role may have no CONNECT on ``postgres``.
DB_SYSTEM_MIN_ODOO_MAJOR = 20
_BAKED_OPERATION_PARAMS = (
    DB_RESTORE_PARAM,
    DB_DROP_PARAM,
    DB_BACKUP_PARAM,
    SQL_EXECUTE_PARAM,
    SET_ADMIN_PASS_PARAM,
    EXPORT_PO_FILES,
    GET_DB_LIST_PARAM,
)

_MSG_BAKED_OPS_SKIPPED = _(
    "cluster: ignoring operations baked into the image at build time: {PARAMS}"
)
_MSG_DB_NAME_MISSING = _(
    "Tenant database name is not set: pass -d <name> or PGDATABASE to the pod"
)
_MSG_SECRET_FILE_UNREADABLE = _("Cannot read {ENV} file {PATH}: {DETAIL}")
_MSG_MASTER_PASSWORD_RANDOM = _(
    "{ENV} is not set; using a random Odoo master password for this process"
)
_MSG_CONF_D_FROZEN_KEY = _(
    "{PATH}: option {KEY} is managed by odpm in the cluster scenario and "
    "cannot be set in conf.d"
)
_MSG_CONF_D_UNREADABLE = _("Cannot parse conf.d file {PATH}: {DETAIL}")
_MSG_EFFECTIVE_OPTIONS = _("cluster: effective odoo.conf options: {OPTIONS}")


def _odoo_major(version: str) -> int:
    head = str(version or "").split(".", 1)[0]
    return int(head) if head.isdigit() else 0


def _arg_key(param: str) -> str:
    return param.replace("-", "_").strip("_")


def read_secret(name: str, environ: Mapping[str, str]) -> str | None:
    """Value of ``name`` or the contents of the file named by ``name_FILE``."""
    value = environ.get(name)
    if value:
        return value
    file_env = f"{name}{constants.SECRET_FILE_ENV_SUFFIX}"
    path = (environ.get(file_env) or "").strip()
    if not path:
        return None
    try:
        content = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ClusterConfigError(
            _MSG_SECRET_FILE_UNREADABLE.format(ENV=file_env, PATH=path, DETAIL=exc)
        ) from exc
    return content.strip("\r\n") or None


def master_password(environ: Mapping[str, str]) -> str:
    """Odoo ``admin_passwd`` for the pod; never the Odoo default ``admin``."""
    value = read_secret(constants.ODOO_ADMIN_PASSWD_ENV, environ)
    if value:
        return value
    _logger.warning(
        _MSG_MASTER_PASSWORD_RANDOM.format(ENV=constants.ODOO_ADMIN_PASSWD_ENV)
    )
    return secrets.token_urlsafe(32)


def tenant_admin_credentials(
    environ: Mapping[str, str], *, default_login: str
) -> tuple[str, str | None]:
    login = read_secret(constants.ODPM_DB_ADMIN_LOGIN_ENV, environ) or default_login
    password = read_secret(constants.ODPM_DB_ADMIN_PASSWORD_ENV, environ)
    return login, password


def runtime_odoo_conf_path(environ: Mapping[str, str]) -> str:
    runtime_dir = (
        environ.get(constants.ODPM_RUNTIME_DIR_ENV) or constants.DEFAULT_RUNTIME_DIR
    ).strip()
    return str(PurePosixPath(runtime_dir, constants.RUNTIME_ODOO_CONF_BASENAME))


def apply_conf_d(
    odoo_config_data: dict, directory: str
) -> dict[str, dict[str, str]]:
    """Overlay ``*.conf`` files from *directory* (sorted by name)."""
    merged = {
        section: dict(values) for section, values in (odoo_config_data or {}).items()
    }
    merged.setdefault("options", {})
    frozen = frozen_keys_for_scenario(constants.CLUSTER_SCENARIO)
    for path in sorted(glob.glob(os.path.join(directory, "*.conf"))):
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(path, encoding="utf-8")
        except (OSError, configparser.Error) as exc:
            raise ClusterConfigError(
                _MSG_CONF_D_UNREADABLE.format(PATH=path, DETAIL=exc)
            ) from exc
        for section in parser.sections():
            values = dict(parser.items(section))
            if section == "options":
                for key in values:
                    if key in frozen:
                        raise ClusterConfigError(
                            _MSG_CONF_D_FROZEN_KEY.format(PATH=path, KEY=key)
                        )
            merged.setdefault(section, {}).update(values)
    return merged


def drop_empty_db_connection_options(odoo_config_data: dict) -> dict:
    """Leave unset ``db_*`` out of the file so Odoo/libpq read ``PG*``."""
    options = dict(odoo_config_data.get("options") or {})
    for key in _DB_CONNECTION_KEYS:
        if not str(options.get(key) or "").strip():
            options.pop(key, None)
    return {**odoo_config_data, "options": options}


def masked_options(options: Mapping[str, object]) -> dict[str, object]:
    return {
        key: (
            "***"
            if any(marker in key.lower() for marker in _SECRET_KEY_MARKERS)
            else value
        )
        for key, value in sorted(options.items())
    }


def log_effective_options(odoo_config_data: Mapping[str, Mapping[str, object]]) -> None:
    options = odoo_config_data.get("options") or {}
    rendered = ", ".join(
        f"{key}={value}" for key, value in masked_options(options).items()
    )
    _logger.info(_MSG_EFFECTIVE_OPTIONS.format(OPTIONS=rendered))


def prepare_cluster_start(
    config: ContainerConfig,
    odoo_argv: list[str],
    environ: Mapping[str, str],
) -> list[str]:
    """Rewrite config and Odoo argv for a cluster pod; returns the new argv.

    Baked host flags are ignored (they would run for every tenant on every
    start); only the runtime ``-d`` / ``PGDATABASE`` names the tenant.
    """
    baked = sorted(
        param
        for param in _BAKED_OPERATION_PARAMS
        if config.arguments.get(_arg_key(param))
    )
    if baked:
        _logger.warning(_MSG_BAKED_OPS_SKIPPED.format(PARAMS=", ".join(baked)))

    name = database_name_from_odoo_argv(odoo_argv)
    if not name:
        name = (environ.get(constants.PGDATABASE_ENV) or "").strip() or None
        if name and odoo_argv:
            odoo_argv = [*odoo_argv, "-d", name]
    if not name:
        raise ClusterConfigError(_MSG_DB_NAME_MISSING)
    config.arguments = {"d": name}
    config.run_mode = constants.RUN_MODE_ODOO

    conf_d = (
        environ.get(constants.ODPM_ODOO_CONF_D_ENV) or constants.DEFAULT_ODOO_CONF_D
    ).strip()
    data = apply_conf_d(config.odoo_config_data, conf_d)
    data["options"].update(constants.CLUSTER_ODOO_CONF_FORCED)
    if _odoo_major(config.odoo_version) >= DB_SYSTEM_MIN_ODOO_MAJOR:
        data["options"]["db_system"] = name
    config.odoo_config_data = drop_empty_db_connection_options(data)
    log_effective_options(config.odoo_config_data)

    conf_path = runtime_odoo_conf_path(environ)
    os.makedirs(os.path.dirname(conf_path), exist_ok=True)
    config.docker_path_odoo_conf = conf_path
    return replace_config_arg(odoo_argv, conf_path)
