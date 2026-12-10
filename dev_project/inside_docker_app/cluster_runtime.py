"""Cluster pod start: modes, secrets from env/files, tenant DB name, runtime odoo.conf (ADR-031)."""

from __future__ import annotations

import configparser
import glob
import os
import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from .. import constants
from ..container_config import ContainerConfig
from ..logging import get_module_logger
from ..odoo_conf_keys import frozen_keys_for_scenario
from ..translations import _
from .exceptions import ClusterConfigError
from .odoo_argv import database_name_from_odoo_argv, replace_config_arg
from .secret_mask import register_secret
from .params import (
    DB_BACKUP_PARAM,
    DB_DROP_PARAM,
    DB_RESTORE_PARAM,
    EXPORT_PO_FILES,
    GET_DB_LIST_PARAM,
    SET_ADMIN_PASS_PARAM,
    SQL_EXECUTE_PARAM,
)

if TYPE_CHECKING:
    from .odoo_checker.pg_params import PgConnectionParams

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
_MSG_START = _(
    "cluster: instance mode {INSTANCE_MODE}, run mode {RUN_MODE}, "
    "database {DBNAME}, websocket port {WEBSOCKET_PORT}; PostgreSQL: {PG}; "
    "odoo.conf options: {OPTIONS}"
)
_MSG_INVALID_ENV_VALUE = _("{ENV} must be one of {VALUES}, got {VALUE!r}")
_MSG_INSTANCE_MODE_GUESSED = _("{ENV} is not set; using instance mode {MODE}")
_MSG_SHARED_ODOO_TOO_OLD = _(
    "Instance mode shared needs Odoo {MIN_MAJOR} or newer; the image has Odoo {VERSION}"
)
_MSG_SHARED_DB_ARG = _(
    "Instance mode shared serves many databases; remove -d {DBNAME} from the "
    "pod command (or set {ENV}=single)"
)
_MSG_SHARED_PGDATABASE_IGNORED = _(
    "Instance mode shared: {ENV}={DBNAME} is ignored; the database is chosen by "
    "the site address"
)
_MSG_BOOTSTRAP_DB_REQUIRED = _(
    "Run mode bootstrap_only needs the tenant database as -d <name> on the "
    "command; {ENV} is not used for it"
)
_MSG_DB_NAME_CONFLICT = _(
    "Database name from -d ({ARG}) differs from {ENV} ({ENV_VALUE}); using -d"
)
_MSG_DBFILTER_IGNORED = _("{ENV} is ignored in instance mode single")
_MSG_SHARED_ROLE_MISSING = _(
    "Instance mode shared: the PostgreSQL role is not set; set PGUSER for the pod"
)
_MSG_MODULE_VARS_IGNORED = _(
    "Run mode odoo: {NAMES} ignored; modules are installed and updated only by "
    "run mode bootstrap_only"
)
_MSG_INIT_MODULES_ALL = _(
    "{ENV}=all is not supported; list the modules to install, separated by commas"
)
_MSG_UPDATE_MODULES_ALL_MIXED = _(
    "{ENV}: 'all' cannot be combined with module names"
)
_MSG_UNKNOWN_MODULES = _(
    "{ENV}: modules not found in the image addons paths: {NAMES}"
)


@dataclass(frozen=True)
class ClusterStart:
    """Pod start settings resolved before PostgreSQL is contacted."""

    instance_mode: str
    run_mode: str
    db_name: str | None
    pg_params: PgConnectionParams
    odoo_argv: list[str]
    init_modules: tuple[str, ...] = ()
    update_modules: tuple[str, ...] = ()
    update_all: bool = False

    @property
    def is_shared(self) -> bool:
        return self.instance_mode == constants.INSTANCE_MODE_SHARED

    @property
    def is_bootstrap_only(self) -> bool:
        return self.run_mode == constants.RUN_MODE_BOOTSTRAP_ONLY

    @property
    def has_module_work(self) -> bool:
        return bool(self.init_modules or self.update_modules or self.update_all)


def _odoo_major(version: str) -> int:
    head = str(version or "").split(".", 1)[0]
    return int(head) if head.isdigit() else 0


def _arg_key(param: str) -> str:
    return param.replace("-", "_").strip("_")


def read_secret(name: str, environ: Mapping[str, str]) -> str | None:
    """Value of ``name`` or the contents of the file named by ``name_FILE``."""
    value = environ.get(name)
    if value:
        register_secret(value)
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
    value = content.strip("\r\n") or None
    register_secret(value)
    return value


def master_password(environ: Mapping[str, str], *, warn_random: bool = True) -> str:
    """Odoo ``admin_passwd`` for the pod; never the Odoo default ``admin``."""
    value = read_secret(constants.ODOO_ADMIN_PASSWD_ENV, environ)
    if value:
        return value
    if warn_random:
        _logger.warning(
            _MSG_MASTER_PASSWORD_RANDOM.format(ENV=constants.ODOO_ADMIN_PASSWD_ENV)
        )
    value = secrets.token_urlsafe(32)
    register_secret(value)
    return value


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


def _render_options(options: Mapping[str, object]) -> str:
    return ", ".join(
        f"{key}={value}" for key, value in masked_options(options).items()
    )


def _env_choice(
    environ: Mapping[str, str], name: str, values: Iterable[str]
) -> str | None:
    raw = (environ.get(name) or "").strip()
    if not raw:
        return None
    allowed = tuple(values)
    if raw not in allowed:
        raise ClusterConfigError(
            _MSG_INVALID_ENV_VALUE.format(ENV=name, VALUES=", ".join(allowed), VALUE=raw)
        )
    return raw


def parse_module_list(raw: str | None) -> tuple[str, ...]:
    names: list[str] = []
    for part in (raw or "").split(","):
        name = part.strip()
        if name and name not in names:
            names.append(name)
    return tuple(names)


def available_modules(addons_dirs: Iterable[str]) -> set[str]:
    """Module directories (with ``__manifest__.py`` or ``__openerp__.py``) in *addons_dirs*."""
    found: set[str] = set()
    for directory in addons_dirs:
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir() and any(
                os.path.isfile(os.path.join(entry.path, manifest))
                for manifest in ("__manifest__.py", "__openerp__.py")
            ):
                found.add(entry.name)
    return found


def _check_modules_exist(
    env_name: str, names: Iterable[str], addons_dirs: Iterable[str]
) -> None:
    names = list(names)
    if not names:
        return
    known = available_modules(addons_dirs)
    unknown = [name for name in names if name not in known]
    if unknown:
        raise ClusterConfigError(
            _MSG_UNKNOWN_MODULES.format(ENV=env_name, NAMES=", ".join(unknown))
        )


def _module_lists(
    environ: Mapping[str, str], run_mode: str, addons_dirs: Iterable[str]
) -> tuple[tuple[str, ...], tuple[str, ...], bool]:
    """``(init_modules, update_modules, update_all)`` for the run mode."""
    init_env = constants.ODPM_INIT_MODULES_ENV
    update_env = constants.ODPM_UPDATE_MODULES_ENV
    init_modules = parse_module_list(environ.get(init_env))
    update_modules = parse_module_list(environ.get(update_env))
    if run_mode != constants.RUN_MODE_BOOTSTRAP_ONLY:
        present = [
            name
            for name, values in ((init_env, init_modules), (update_env, update_modules))
            if values
        ]
        if present:
            _logger.warning(_MSG_MODULE_VARS_IGNORED.format(NAMES=", ".join(present)))
        return (), (), False
    if constants.MODULES_ALL in init_modules:
        raise ClusterConfigError(_MSG_INIT_MODULES_ALL.format(ENV=init_env))
    update_all = constants.MODULES_ALL in update_modules
    if update_all and len(update_modules) > 1:
        raise ClusterConfigError(_MSG_UPDATE_MODULES_ALL_MIXED.format(ENV=update_env))
    addons_dirs = list(addons_dirs)
    _check_modules_exist(init_env, init_modules, addons_dirs)
    if update_all:
        return init_modules, (), True
    _check_modules_exist(update_env, update_modules, addons_dirs)
    return init_modules, update_modules, False


def _resolve_database_name(
    odoo_argv: list[str],
    environ: Mapping[str, str],
    *,
    instance_mode: str,
    run_mode: str,
) -> tuple[str | None, list[str]]:
    """Tenant database name for the modes and the argv to exec (``-d`` added if needed)."""
    arg_name = database_name_from_odoo_argv(odoo_argv)
    env_name = (environ.get(constants.PGDATABASE_ENV) or "").strip() or None
    if arg_name and env_name and arg_name != env_name:
        _logger.warning(
            _MSG_DB_NAME_CONFLICT.format(
                ARG=arg_name, ENV=constants.PGDATABASE_ENV, ENV_VALUE=env_name
            )
        )
    if run_mode == constants.RUN_MODE_BOOTSTRAP_ONLY:
        if not arg_name:
            raise ClusterConfigError(
                _MSG_BOOTSTRAP_DB_REQUIRED.format(ENV=constants.PGDATABASE_ENV)
            )
        return arg_name, odoo_argv
    if instance_mode == constants.INSTANCE_MODE_SHARED:
        if arg_name:
            raise ClusterConfigError(
                _MSG_SHARED_DB_ARG.format(
                    DBNAME=arg_name, ENV=constants.ODPM_INSTANCE_MODE_ENV
                )
            )
        if env_name:
            _logger.warning(
                _MSG_SHARED_PGDATABASE_IGNORED.format(
                    ENV=constants.PGDATABASE_ENV, DBNAME=env_name
                )
            )
        return None, odoo_argv
    name = arg_name or env_name
    if not name:
        raise ClusterConfigError(_MSG_DB_NAME_MISSING)
    if not arg_name and odoo_argv:
        odoo_argv = [*odoo_argv, "-d", name]
    return name, odoo_argv


def _instance_mode(environ: Mapping[str, str], odoo_argv: list[str]) -> str:
    explicit = _env_choice(
        environ, constants.ODPM_INSTANCE_MODE_ENV, constants.INSTANCE_MODE_VALUES
    )
    if explicit:
        return explicit
    has_name = bool(
        database_name_from_odoo_argv(odoo_argv)
        or (environ.get(constants.PGDATABASE_ENV) or "").strip()
    )
    mode = constants.INSTANCE_MODE_SINGLE if has_name else constants.INSTANCE_MODE_SHARED
    _logger.warning(
        _MSG_INSTANCE_MODE_GUESSED.format(
            ENV=constants.ODPM_INSTANCE_MODE_ENV, MODE=mode
        )
    )
    return mode


def _shared_defaults(manifest_keys: Iterable[str]) -> dict[str, str]:
    skip = set(manifest_keys)
    return {
        key: value
        for key, value in constants.SHARED_ODOO_CONF_DEFAULTS.items()
        if key not in skip
    }


def _runtime_odoo_config_data(
    config: ContainerConfig,
    environ: Mapping[str, str],
    *,
    instance_mode: str,
    db_name: str | None,
) -> dict:
    """Mode defaults, then baked manifest values, then conf.d, then forced keys."""
    shared = instance_mode == constants.INSTANCE_MODE_SHARED
    base = {
        section: dict(values)
        for section, values in (config.odoo_config_data or {}).items()
    }
    if shared:
        base.setdefault("options", {}).update(
            _shared_defaults(config.odoo_conf_manifest_keys)
        )
    conf_d = (
        environ.get(constants.ODPM_ODOO_CONF_D_ENV) or constants.DEFAULT_ODOO_CONF_D
    ).strip()
    data = apply_conf_d(base, conf_d)
    options = data["options"]
    options.update(constants.CLUSTER_ODOO_CONF_FORCED)
    dbfilter_override = (environ.get(constants.ODPM_DBFILTER_ENV) or "").strip()
    if shared:
        options["dbfilter"] = dbfilter_override or constants.SHARED_DBFILTER
    else:
        if dbfilter_override:
            _logger.warning(
                _MSG_DBFILTER_IGNORED.format(ENV=constants.ODPM_DBFILTER_ENV)
            )
        if db_name and _odoo_major(config.odoo_version) >= DB_SYSTEM_MIN_ODOO_MAJOR:
            options["db_system"] = db_name
    return drop_empty_db_connection_options(data)


def prepare_cluster_start(
    config: ContainerConfig,
    odoo_argv: list[str],
    environ: Mapping[str, str],
) -> ClusterStart:
    """Resolve modes, rewrite config and the Odoo argv for a cluster pod.

    Baked host flags are ignored (they would run for every tenant on every
    start); only the runtime ``-d`` / ``PGDATABASE`` names the tenant. All
    configuration errors surface here, before PostgreSQL is contacted.
    """
    from .odoo_checker.pg_params import resolve_pg_params  # noqa: PLC0415  # cycle

    baked = sorted(
        param
        for param in _BAKED_OPERATION_PARAMS
        if config.arguments.get(_arg_key(param))
    )
    if baked:
        _logger.warning(_MSG_BAKED_OPS_SKIPPED.format(PARAMS=", ".join(baked)))

    run_mode = (
        _env_choice(environ, constants.ODPM_RUN_MODE_ENV, constants.RUN_MODE_VALUES)
        or constants.RUN_MODE_ODOO
    )
    instance_mode = _instance_mode(environ, odoo_argv)
    if (
        instance_mode == constants.INSTANCE_MODE_SHARED
        and _odoo_major(config.odoo_version) < constants.SHARED_MIN_ODOO_MAJOR
    ):
        raise ClusterConfigError(
            _MSG_SHARED_ODOO_TOO_OLD.format(
                MIN_MAJOR=constants.SHARED_MIN_ODOO_MAJOR, VERSION=config.odoo_version
            )
        )
    name, odoo_argv = _resolve_database_name(
        odoo_argv, environ, instance_mode=instance_mode, run_mode=run_mode
    )
    init_modules, update_modules, update_all = _module_lists(
        environ, run_mode, config.docker_dirs_with_addons or ()
    )
    config.arguments = {"d": name} if name else {}
    config.run_mode = run_mode
    config.odoo_config_data = _runtime_odoo_config_data(
        config, environ, instance_mode=instance_mode, db_name=name
    )
    options = config.odoo_config_data["options"]

    pg_params = resolve_pg_params(options, environ)
    register_secret(pg_params.password.value)
    if instance_mode == constants.INSTANCE_MODE_SHARED and not pg_params.user.value:
        raise ClusterConfigError(_MSG_SHARED_ROLE_MISSING)

    _logger.info(
        _MSG_START.format(
            INSTANCE_MODE=instance_mode,
            RUN_MODE=run_mode,
            DBNAME=name or "-",
            WEBSOCKET_PORT=options.get(constants.WEBSOCKET_PORT_KEY) or "-",
            PG=pg_params.describe(),
            OPTIONS=_render_options(options),
        )
    )

    conf_path = runtime_odoo_conf_path(environ)
    os.makedirs(os.path.dirname(conf_path), exist_ok=True)
    config.docker_path_odoo_conf = conf_path
    return ClusterStart(
        instance_mode=instance_mode,
        run_mode=run_mode,
        db_name=name,
        pg_params=pg_params,
        odoo_argv=replace_config_arg(odoo_argv, conf_path),
        init_modules=init_modules,
        update_modules=update_modules,
        update_all=update_all,
    )
