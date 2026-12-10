"""Effective PostgreSQL connection values: odoo.conf, then PG* env, then defaults.

Mirrors how Odoo connects: empty ``db_*`` options are not passed to libpq, which
then reads ``PGHOST`` / ``PGPORT`` / ``PGUSER`` / ``PGPASSWORD`` itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ... import constants
from ..exceptions import ClusterConfigError
from ...translations import _

DEFAULT_PG_HOST = "localhost"
DEFAULT_PG_PORT = 5432

SOURCE_ODOO_CONF = "odoo.conf"
SOURCE_DEFAULT = "default"

_PARAM_ENV = {
    "host": "PGHOST",
    "port": "PGPORT",
    "user": "PGUSER",
    "password": "PGPASSWORD",
}


@dataclass(frozen=True)
class PgParam:
    value: str | None
    source: str


@dataclass(frozen=True)
class PgConnectionParams:
    host: PgParam
    port: PgParam
    user: PgParam
    password: PgParam

    @property
    def port_number(self) -> int:
        try:
            return int(self.port.value or DEFAULT_PG_PORT)
        except ValueError as exc:
            raise ClusterConfigError(
                _("Invalid PostgreSQL port {VALUE!r} (from {SOURCE})").format(
                    VALUE=self.port.value, SOURCE=self.port.source
                )
            ) from exc

    @property
    def is_unix_socket(self) -> bool:
        return bool(self.host.value and self.host.value.startswith("/"))

    def connect_kwargs(self) -> dict[str, object]:
        """psycopg2.connect keyword arguments (unset values left to libpq)."""
        kwargs: dict[str, object] = {
            "host": self.host.value,
            "port": self.port_number,
        }
        if self.user.value:
            kwargs["user"] = self.user.value
        if self.password.value:
            kwargs["password"] = self.password.value
        return kwargs

    def describe(self) -> str:
        """Human-readable origin of each value; never includes the password."""
        password_state = "set" if self.password.value else "not set"
        return (
            f"host={self.host.value} ({self.host.source}), "
            f"port={self.port.value or DEFAULT_PG_PORT} ({self.port.source}), "
            f"user={self.user.value or '-'} ({self.user.source}), "
            f"password {password_state} ({self.password.source})"
        )


def _pick(
    name: str,
    options: Mapping[str, object],
    environ: Mapping[str, str],
    default: str | None,
) -> PgParam:
    raw = options.get(f"db_{name}")
    if raw not in (None, False) and str(raw).strip() and str(raw) != "False":
        return PgParam(str(raw).strip(), SOURCE_ODOO_CONF)
    env_name = _PARAM_ENV[name]
    env_value = (environ.get(env_name) or "").strip()
    if env_value:
        return PgParam(env_value, env_name)
    return PgParam(default, SOURCE_DEFAULT)


def resolve_pg_params(
    options: Mapping[str, object], environ: Mapping[str, str]
) -> PgConnectionParams:
    return PgConnectionParams(
        host=_pick("host", options, environ, DEFAULT_PG_HOST),
        port=_pick("port", options, environ, str(DEFAULT_PG_PORT)),
        user=_pick("user", options, environ, None),
        password=_pick("password", options, environ, None),
    )


def positive_int_from_env(
    environ: Mapping[str, str], name: str, default: int
) -> int:
    raw = (environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ClusterConfigError(
            _("{ENV} must be a positive integer, got {VALUE!r}").format(
                ENV=name, VALUE=raw
            )
        ) from exc
    if value <= 0:
        raise ClusterConfigError(
            _("{ENV} must be a positive integer, got {VALUE!r}").format(
                ENV=name, VALUE=raw
            )
        )
    return value


def pg_wait_timeout(environ: Mapping[str, str]) -> int:
    return positive_int_from_env(
        environ,
        constants.ODPM_PG_WAIT_TIMEOUT_ENV,
        constants.DEFAULT_PG_WAIT_TIMEOUT,
    )
