from __future__ import annotations

import socket
import time

from ... import constants
from ...translations import _
from ..exceptions import PostgresError, TenantDatabaseError
from ...logging import get_module_logger

_logger = get_module_logger(__name__)

_MSG_STARTUP_TIMEOUT = _("PostgreSQL startup timeout exceeded")
_MSG_PORT_CHECK_ERROR = _("Error checking PostgreSQL port: {DETAIL}")
_MSG_VERIFY_TIMEOUT = _(
    "PostgreSQL credentials check timed out after {SECONDS}s for database {DBNAME}"
)
_MSG_MAX_ATTEMPTS = _("PostgreSQL credentials check failed after {ATTEMPTS} attempts")
_MSG_ROLE_MISSING = _("PostgreSQL role {USER} does not exist")
_MSG_AUTH_FAILED = _("PostgreSQL authentication failed for role {USER}")
_MSG_STILL_STARTING = _("PostgreSQL is still starting up")
_MSG_CONNECTION_FAILED = _("PostgreSQL connection failed: {DETAIL}")
_MSG_UNEXPECTED = _("Unexpected PostgreSQL connection error: {DETAIL}")
_MSG_PSYCOPG2_REQUIRED = _("psycopg2 is required.")
_MSG_DB_MISSING_ALLOW = _(
    "PostgreSQL database {DBNAME} does not exist yet; "
    "credentials are valid against the cluster and the database may be created later."
)
_MSG_DB_MISSING = _(
    "PostgreSQL database {DBNAME} does not exist; it must be created before the pod starts"
)

_MSG_CONNECT_DENIED = _(
    "PostgreSQL role {USER} has no permission to connect to database {DBNAME}"
)

_SQLSTATE_INSUFFICIENT_PRIVILEGE = "42501"
_SQLSTATE_INVALID_CATALOG_NAME = "3D000"

_TRANSIENT_SUBSTRINGS = (
    "starting up",
    "connection refused",
    "in recovery mode",
    "not yet accepting connections",
)


def _classify_operational_error(exc: Exception, *, user: str) -> str:
    text = str(exc).lower()
    if "role" in text and "does not exist" in text:
        return _MSG_ROLE_MISSING.format(USER=user)
    if "password authentication failed" in text:
        return _MSG_AUTH_FAILED.format(USER=user)
    if _is_transient_operational_error(exc):
        return _MSG_STILL_STARTING
    return _MSG_CONNECTION_FAILED.format(DETAIL=str(exc))


def _is_auth_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        ("role" in text and "does not exist" in text)
        or "password authentication failed" in text
        or "no pg_hba.conf entry" in text
        or "no password supplied" in text
    )


def _is_transient_operational_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(part in text for part in _TRANSIENT_SUBSTRINGS)


def _pgcode(exc: Exception) -> str | None:
    return getattr(exc, "pgcode", None) or None


def is_connect_denied_error(exc: Exception) -> bool:
    """Role exists and authenticated but lacks CONNECT on the database."""
    code = _pgcode(exc)
    if code:
        return code == _SQLSTATE_INSUFFICIENT_PRIVILEGE
    return "permission denied for database" in str(exc).lower()


def _is_missing_database_error(exc: Exception) -> bool:
    code = _pgcode(exc)
    if code:
        return code == _SQLSTATE_INVALID_CATALOG_NAME
    text = str(exc).lower()
    return "database" in text and "does not exist" in text and "role" not in text


class PostgresWaiter:
    def __init__(self, host='localhost', port=5432, timeout=60, check_interval=2):
        """
        Initialization of waiting parameters
        :param host: PostgreSQL server host
        :param port: PostgreSQL server port
        :param timeout: Maximum waiting time (seconds)
        :param check_interval: Check interval (seconds)
        """
        self.host = host
        self.port = port
        self.timeout = timeout
        self.check_interval = check_interval
        self.start_time = time.time()

    def is_postgres_up(self):
        """
        Check PostgreSQL server availability
        :return: True if server is available, False otherwise
        """
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(self.check_interval)  # Timeout for connection attempt
                result = s.connect_ex((self.host, self.port))
                return result == 0
        except Exception as e:
            _logger.error(_MSG_PORT_CHECK_ERROR.format(DETAIL=e))
            return False

    def wait_for_postgres(self):
        """
        Main method for waiting for PostgreSQL to start
        """
        _logger.info(f"Waiting for PostgreSQL on {self.host}:{self.port}")

        while True:
            elapsed_time = time.time() - self.start_time
            if elapsed_time >= self.timeout:
                message = _MSG_STARTUP_TIMEOUT
                _logger.error(message)
                raise PostgresError(
                    message, exit_code=constants.EXIT_POSTGRES_UNAVAILABLE
                )

            if self.is_postgres_up():
                _logger.info("PostgreSQL is up and running")
                break

            _logger.info(f"PostgreSQL is not available yet. Waiting {self.check_interval} seconds...")
            time.sleep(self.check_interval)

    def verify_postgres_credentials(
        self,
        dbname: str,
        user: str | None,
        password: str | None,
        *,
        max_attempts: int | None = None,
        allow_missing: bool = False,
        missing_message: str | None = None,
        denied_message: str | None = None,
    ) -> None:
        """Verify PostgreSQL credentials; retry transient startup/recovery errors.

        *missing_message* / *denied_message* replace the default text for a
        missing database (exit 12) and a refused CONNECT (exit 11).
        """
        try:
            import psycopg2  # noqa: PLC0415  # optional
            from psycopg2 import OperationalError  # noqa: PLC0415  # optional
        except ImportError as exc:
            message = _MSG_PSYCOPG2_REQUIRED
            _logger.error(message)
            raise PostgresError(message, exit_code=2) from exc

        start = time.time()
        attempt = 0

        while True:
            attempt += 1
            elapsed = time.time() - start

            if self.timeout and elapsed >= self.timeout:
                message = _MSG_VERIFY_TIMEOUT.format(
                    SECONDS=int(self.timeout),
                    DBNAME=dbname,
                )
                _logger.error(message)
                raise PostgresError(
                    message, exit_code=constants.EXIT_POSTGRES_UNAVAILABLE
                )

            if max_attempts and attempt > max_attempts:
                message = _MSG_MAX_ATTEMPTS.format(ATTEMPTS=max_attempts)
                _logger.error(message)
                raise PostgresError(
                    message, exit_code=constants.EXIT_POSTGRES_UNAVAILABLE
                )

            _logger.info(
                f"Attempt {attempt} | Elapsed: {elapsed:.1f}s | Checking '{dbname}'..."
            )

            try:
                conn = psycopg2.connect(
                    host=self.host,
                    port=self.port,
                    dbname=dbname,
                    user=user,
                    password=password,
                    connect_timeout=5,
                )
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                conn.close()

                _logger.info(f"Database '{dbname}' is successfully available and ready.")
                return

            except OperationalError as exc:
                if is_connect_denied_error(exc):
                    message = denied_message or _MSG_CONNECT_DENIED.format(
                        USER=user or "", DBNAME=dbname
                    )
                    _logger.error(message)
                    raise PostgresError(
                        message, exit_code=constants.EXIT_POSTGRES_AUTH_FAILED
                    ) from exc
                if _is_missing_database_error(exc):
                    if allow_missing:
                        _logger.info(_MSG_DB_MISSING_ALLOW.format(DBNAME=dbname))
                        return
                    message = missing_message or _MSG_DB_MISSING.format(DBNAME=dbname)
                    _logger.error(message)
                    raise TenantDatabaseError(
                        message, exit_code=constants.EXIT_TENANT_DB_MISSING
                    ) from exc
                if _is_transient_operational_error(exc):
                    _logger.warning(f"Database not ready yet: {exc}")
                else:
                    message = _classify_operational_error(exc, user=user or "")
                    _logger.error(message)
                    exit_code = (
                        constants.EXIT_POSTGRES_AUTH_FAILED
                        if _is_auth_error(exc)
                        else 1
                    )
                    raise PostgresError(message, exit_code=exit_code) from exc
            except Exception as exc:
                message = _MSG_UNEXPECTED.format(DETAIL=exc)
                _logger.error(message)
                raise PostgresError(message) from exc

            delay = min(self.check_interval * (1.2 ** (attempt - 1)), 30)
            _logger.info(f"Waiting {delay:.1f}s...")
            time.sleep(delay)

    def wait_for_postgres_db(self, dbname, user, password, max_attempts=None):
        """ Backward-compatible alias for credential verification."""
        self.verify_postgres_credentials(
            dbname,
            user,
            password,
            max_attempts=max_attempts,
        )
