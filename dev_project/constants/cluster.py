"""Cluster scenario: pod runtime environment, odoo.conf values, exit codes (ADR-031)."""

# odoo.conf values for the cluster bake. Defaults may be overridden by the
# manifest (scenarios.cluster) and conf.d; forced keys may not.
CLUSTER_ODOO_CONF_DEFAULTS = {
    # Odoo 20 listens on 127.0.0.1 by default; the pod must be reachable.
    "http_interface": "0.0.0.0",
    "proxy_mode": "True",
    "db_maxconn": "8",
    "logfile": "",
    "test_enable": "False",
}
CLUSTER_ODOO_CONF_FORCED = {
    "db_host": "",
    "db_port": "",
    "db_user": "",
    "db_password": "",
    "dbfilter": "",
    "list_db": "False",
}

# Pod environment (read inside the container at start).
ODPM_PG_WAIT_TIMEOUT_ENV = "ODPM_PG_WAIT_TIMEOUT"
DEFAULT_PG_WAIT_TIMEOUT = 60
ODPM_DB_INIT_LOCK_TIMEOUT_ENV = "ODPM_DB_INIT_LOCK_TIMEOUT"
DEFAULT_DB_INIT_LOCK_TIMEOUT = 900
DB_INIT_LOCK_POLL_INTERVAL = 2
ODOO_ADMIN_PASSWD_ENV = "ODOO_ADMIN_PASSWD"
ODPM_DB_ADMIN_LOGIN_ENV = "ODPM_DB_ADMIN_LOGIN"
ODPM_DB_ADMIN_PASSWORD_ENV = "ODPM_DB_ADMIN_PASSWORD"
SECRET_FILE_ENV_SUFFIX = "_FILE"
ODPM_ODOO_CONF_D_ENV = "ODPM_ODOO_CONF_D"
DEFAULT_ODOO_CONF_D = "/etc/odoo/conf.d"
ODPM_RUNTIME_DIR_ENV = "ODPM_RUNTIME_DIR"
DEFAULT_RUNTIME_DIR = "/tmp/odpm"
RUNTIME_ODOO_CONF_BASENAME = "odoo.conf"
PGDATABASE_ENV = "PGDATABASE"
PGPASSWORD_ENV = "PGPASSWORD"

# Instance mode: one tenant per pod (single) or one Odoo for many tenants (shared).
ODPM_INSTANCE_MODE_ENV = "ODPM_INSTANCE_MODE"
INSTANCE_MODE_SINGLE = "single"
INSTANCE_MODE_SHARED = "shared"
INSTANCE_MODE_VALUES = (INSTANCE_MODE_SINGLE, INSTANCE_MODE_SHARED)
ODPM_RUN_MODE_ENV = "ODPM_RUN_MODE"
ODPM_INIT_MODULES_ENV = "ODPM_INIT_MODULES"
ODPM_UPDATE_MODULES_ENV = "ODPM_UPDATE_MODULES"
ODPM_DBFILTER_ENV = "ODPM_DBFILTER"
MODULES_ALL = "all"
SHARED_MIN_ODOO_MAJOR = 16
SHARED_DBFILTER = "^%d$"
# Applied only to keys the project manifest does not set; conf.d still wins.
SHARED_ODOO_CONF_DEFAULTS = {
    "workers": "2",
    "gevent_port": "8072",
}
WEBSOCKET_PORT_KEY = "gevent_port"
POSTGRES_SERVICE_DB = "postgres"

# Container bootstrap exit codes (before exec of Odoo).
EXIT_UNEXPECTED = 1
EXIT_POSTGRES_UNAVAILABLE = 10
EXIT_POSTGRES_AUTH_FAILED = 11
EXIT_TENANT_DB_MISSING = 12
EXIT_TENANT_DB_PARTIAL = 13
EXIT_CLUSTER_CONFIG_INVALID = 14
EXIT_MODULES_FAILED = 15
