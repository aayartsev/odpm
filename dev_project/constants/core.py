import os
import platform

ARCH = str(platform.machine()).lower()

DATABASE_NAME_INSTANCE = "db"
DEFAULT_POSTGRES_SERVICE_NAME = DATABASE_NAME_INSTANCE
POSTGRES_SERVICE_NAME_ENV = "POSTGRES_SERVICE_NAME"
ODPM_COMPOSE_PREFIX_ENV = "ODPM_COMPOSE_PREFIX"
ODPM_COMPOSE_SUFFIX_ENV = "ODPM_COMPOSE_SUFFIX"
ODPM_PORT_OFFSET_ENV = "ODPM_PORT_OFFSET"
ODPM_COMPOSE_NETWORK_ENV = "ODPM_COMPOSE_NETWORK"
ODPM_COMPOSE_NETWORK_EXTERNAL_ENV = "ODPM_COMPOSE_NETWORK_EXTERNAL"
ODPM_BASE_IMAGE_PROFILE_ENV = "ODPM_BASE_IMAGE_PROFILE"
ODPM_SECURITY_PROFILE_ENV = "ODPM_SECURITY_PROFILE"
DEBUGGER_DEFAULT_PORT = 5678
DEBUGGER_DOCKER_PORT = DEBUGGER_DEFAULT_PORT
ODOO_DEFAULT_PORT = 8069
ODOO_DOCKER_PORT = ODOO_DEFAULT_PORT
POSTGRES_DEFAULT_PORT = 5432
POSTGRES_DOCKER_PORT = POSTGRES_DEFAULT_PORT
GEVENT_DEFAULT_PORT = 8072
GEVENT_DOCKER_PORT = GEVENT_DEFAULT_PORT

# Developer compose: hide noisy third-party DeprecationWarning from docutils in Odoo logs.
PYTHONWARNINGS_ENV = "PYTHONWARNINGS"
PYTHONWARNINGS_DEV_DOCUTILS = "ignore::DeprecationWarning:docutils"

DEBUGGER_UNIT_NAME = "Odoo: Remote Attach"
GITLINK_TYPE_GIT = "git"
GITLINK_TYPE_HTTP = "http"
GITLINK_TYPE_SSH = "ssh"
GITLINK_TYPE_FILE = "local_filesystem"
TYPE_PROJECT_PROJECT = "project"
TYPE_PROJECT_MODULE = "module"

# Identity inside Odoo/Postgres Docker containers (never tied to the host login).
CONTAINER_USER_UID = "9999"
CONTAINER_USER_GID = CONTAINER_USER_UID
CONTAINER_USER = "odoo"
CONTAINER_PASSWORD = CONTAINER_USER

# Host OS user (Linux: real uid/name for docker group checks and permissions).
HOST_USER = CONTAINER_USER
HOST_USER_UID = CONTAINER_USER_UID
HOST_USER_GID = CONTAINER_USER_GID

LINUX_DOCKER_GROUPNAME = "docker"
if ARCH == "x86_64":
    ARCH = "amd64"
if ARCH == "aarch64":
    ARCH = "arm64"

if platform.system() == "Linux":
    import pwd

    HOST_USER_UID = os.getuid()
    HOST_USER_GID = os.getgid()
    HOST_USER = pwd.getpwuid(HOST_USER_UID)[0]

# Backward-compatible aliases for container identity (always odoo / 9999).
CURRENT_USER_UID = CONTAINER_USER_UID
CURRENT_USER_GID = CONTAINER_USER_GID
CURRENT_USER = CONTAINER_USER
CURRENT_PASSWORD = CONTAINER_PASSWORD
# https://github.com/docker-library/docs/blob/master/postgres/README.md
# Warning: the Docker specific variables will only have an effect if you start the container with a data directory that is empty; any pre-existing database will be left untouched on container startup.
# In this case you need to delete old data or use old variables
# Legacy (<=17) PGDATA mount; prefer database.postgres_paths helpers for version-aware paths.
POSTGRES_CONTAINER_DATA_DIR = "/var/lib/postgresql/data"
POSTGRES_CONTAINER_OS_USER = "postgres"
# Cluster bootstrap / odpm admin role (compose POSTGRES_USER on empty data dir).
POSTGRES_ADMIN_USER = "postgres"
POSTGRES_ODOO_USER = CONTAINER_USER
POSTGRES_ODOO_PASS = CONTAINER_PASSWORD
POSTGRES_ODOO_HOST = DATABASE_NAME_INSTANCE
POSTGRES_ODOO_PORT = POSTGRES_DOCKER_PORT

DOCKER_WORKING_MESSAGE = "Version"
GIT_WORKING_MESSAGE = "git version"
DOCKER_COMPOSE_WORKING_MESSAGE = "docker compose version"

MESSAGE_MARKER = "#MESSAGE#"
ADMIN_PASSWD_MESSAGE = "#ADMIN_PASSWD_MESSAGE#"
DO_NOT_CHANGE_PARAM = "#DO_NOT_CHANGE_PARAM#"
POSTGRES_ODOO_USER_MARKER = "#POSTGRES_ODOO_USER_MARKER#"
POSTGRES_ODOO_PASS_MARKER = "#POSTGRES_ODOO_PASS_MARKER#"
POSTGRES_ODOO_HOST_MARKER = "#POSTGRES_ODOO_HOST_MARKER#"
POSTGRES_ODOO_PORT_MARKER = "#POSTGRES_ODOO_PORT_MARKER#"
ODOO_PORT_MARKER = "#ODOO_PORT_MARKER#"

ODOO_CONFIG_TEMPLATE_MARKERS = [
    DO_NOT_CHANGE_PARAM,
    ADMIN_PASSWD_MESSAGE,
    POSTGRES_ODOO_USER_MARKER,
    POSTGRES_ODOO_PASS_MARKER,
    POSTGRES_ODOO_HOST_MARKER,
    POSTGRES_ODOO_PORT_MARKER,
    ODOO_PORT_MARKER,
]

ODOO_GIT_LINK = "https://github.com/odoo/odoo.git"
ODOO_DEFAULT_BUILD_DATE = "latest"

# Platform git: keep shallow clone; extend history only for odoo_build_date checkout.
PLATFORM_GIT_CLONE_DEPTH = 1
PLATFORM_BUILD_DATE_SHALLOW_SINCE_DAYS = 31
PLATFORM_BUILD_DATE_FETCH_DEEPEN_STEP = 500
PLATFORM_BUILD_DATE_FETCH_DEEPEN_MAX = 10000

DEFAULT_DEBUGPY = "debugpy==1.6.3"
DEBUGPY = {
    "3.7": DEFAULT_DEBUGPY,
    "3.8": DEFAULT_DEBUGPY,
    "3.9": DEFAULT_DEBUGPY,
    "3.10": "debugpy==1.7.0",
    "3.11": "debugpy==1.7.0",
    "3.12": "debugpy==1.7.0",
    "3.13": "debugpy==1.8.0",
    "3.14": "debugpy==1.8.0",
}

# PyCharm Debug Server (pydevd_connect). Pin targets 2024.3; see ide-debug docs if IDE mismatches.
DEFAULT_PYDEVD_PYCHARM = "pydevd-pycharm==243.25659.43"
PYDEVD_PYCHARM = {
    "3.7": DEFAULT_PYDEVD_PYCHARM,
    "3.8": DEFAULT_PYDEVD_PYCHARM,
    "3.9": DEFAULT_PYDEVD_PYCHARM,
    "3.10": DEFAULT_PYDEVD_PYCHARM,
    "3.11": DEFAULT_PYDEVD_PYCHARM,
    "3.12": DEFAULT_PYDEVD_PYCHARM,
    "3.13": DEFAULT_PYDEVD_PYCHARM,
    "3.14": DEFAULT_PYDEVD_PYCHARM,
}

DEFAULT_VENV_BOOTSTRAP = [
    "cython<3.0",
    "wheel",
]
VENV_BOOTSTRAP_PACKAGES = {
    # setuptools 58+ dropped use_2to3; Odoo 11 (and similar) still ship
    # feedparser/suds-jurko/vatnumber that require it → keep 57.5.0 on 3.7/3.8.
    "3.7": ["cython<3.0", "setuptools==57.5.0", "wheel"],
    "3.8": ["cython<3.0", "setuptools==57.5.0", "wheel"],
    "3.9": ["cython<3.0", "setuptools==65.5.0", "wheel"],
    "3.10": ["setuptools==69.5.1", "cython<3.0", "wheel<0.46"],
    "3.11": ["cython<3.0", "setuptools==75.1.0", "wheel"],
    "3.12": ["cython<3.0", "setuptools==75.1.0", "wheel"],
    "3.13": ["cython<3.0", "setuptools==80", "wheel"],
    "3.14": ["cython<3.0", "setuptools==80", "wheel"],
}

DEFAULT_POSTGRES_VERSION = "13"
DEFAULT_PYTHON_VERSION = "3.7"
DEFAULT_DISTRO_NAME = "debian"
DEFAULT_DISTRO_VERSION = "11"
DISTRO_INFO = {
    "debian": {
        "11": "bullseye",
        "12": "bookworm",
        "13": "trixie",
    },
}

# Debian versions whose apt pools are no longer complete on live mirrors
# (deb.debian.org / country mirrors). After LTS/EOL, indexes may still list
# packages while .deb files 404 — point base Dockerfiles at archive.debian.org.
# Add a version here deliberately when the next release leaves the live mirrors.
DEBIAN_APT_ARCHIVE_VERSIONS = frozenset({"11"})
DEBIAN_APT_ARCHIVE_MIRROR = "http://archive.debian.org/debian"
DEBIAN_APT_ARCHIVE_SECURITY_MIRROR = "http://archive.debian.org/debian-security"

# git rev-parse --abbrev-ref HEAD
ODOO_LATEST_VERSION = "20.0"
ODOO_VERSION_DEFAULT_ENV = {
    "20.0": {
        "python_version": "3.14",
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": "13",
        "postgres_version": "18",
    },
    "19.0": {
        "python_version": "3.12",
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": "13",
    },
    "18.0": {
        "python_version": "3.12",
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": "13",
    },
    "17.0": {
        "python_version": "3.10",
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": "12",
    },
    "16.0": {
        "python_version": "3.10",
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
    "15.0": {
        "python_version": DEFAULT_PYTHON_VERSION,
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
    "14.0": {
        "python_version": DEFAULT_PYTHON_VERSION,
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
    "13.0": {
        "python_version": DEFAULT_PYTHON_VERSION,
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
    "12.0": {
        "python_version": DEFAULT_PYTHON_VERSION,
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
    "11.0": {
        "python_version": DEFAULT_PYTHON_VERSION,
        "distro_name": DEFAULT_DISTRO_NAME,
        "distro_version": DEFAULT_DISTRO_VERSION,
    },
}

DEFAULT_LOCALE = "en_US"
ODPM_LOCALE_ENV_KEY = "ODPM_LOCALE"

MODULE_FILES = ("__manifest__.py", "__openerp__.py", "__odoo__.py", "__terp__.py")

####
# Default user_settings.json values
####
DEFAULT_LIST_OF_MODULES = ""
DEFAULT_INIT_MODULES = DEFAULT_LIST_OF_MODULES
DEFAULT_UPDATE_MODULES = DEFAULT_LIST_OF_MODULES
# Default values for database creation
DEFAULT_DB_CREATION_DATA_DB_LANG = "en_US"
DEFAULT_DB_CREATION_DATA_DB_COUNTRY_CODE = None
DEFAULT_DB_CREATION_DATA_CREATE_DEMO = False
DEFAULT_DB_CREATION_DATA_DB_DEFAULT_ADMIN_LOGIN = "admin"
DEFAULT_DB_CREATION_DATA_DB_DEFAULT_ADMIN_PASSWORD = "admin"

DEFAULT_DB_CREATION_DATA = {}
DEFAULT_UPDATE_GIT_REPOS = False
DEFAULT_CLEAN_GIT_REPOS = False
DEFAULT_CHECK_SYSTEM = True
DEFAULT_DB_MANAGER_PASSWORD = "1"
DEFAULT_DEV_MODE = False
# Odoo ``--dev`` features (comma-separated in user_settings.json ``dev_mode``).
# ``all`` is an alias for xml,reload,qweb,access on Odoo 19+ (see Odoo CLI docs).
ODOO_DEV_MODE_ALL = "all"
ODOO_DEV_MODE_FEATURES = ("reload", "qweb", "werkzeug", "xml", "access")
# Odoo autoreload (--dev=reload|all) on Linux uses the PyPI ``inotify`` package.
ODOO_AUTORELOAD_PACKAGE_NAMES = ("inotify", "watchdog")
ODOO_AUTORELOAD_INOTIFY_REQUIREMENT = "inotify"

# Odoo core type stubs for IDE static analysis (developer scenario only).
# Source: https://github.com/odoo-ide/odoo-stubs — branches X.0 per Odoo major; not needed >= 19.
# Older branches publish distribution name odooN-stubs (e.g. odoo11-stubs); 17+ use odoo-stubs.
ODOO_STUBS_MIN_ODOO_MAJOR_WITH_BUILTIN_TYPING = 19
ODOO_STUBS_PACKAGE_NAMES = ("odoo-stubs", "odoo_stubs")
ODOO_STUBS_GIT_REPO = "https://github.com/odoo-ide/odoo-stubs.git"
DEFAULT_DEVELOPING_PROJECT = ""
DEFAULT_PRE_COMMIT_MAP_FILES = []
DEFAULT_SQL_QUERIES = []
DEFAULT_USE_OCA_DEPENDENCIES = False
DEFAULT_CREATE_MODULE_LINKS = False

VENV_LOCK_KEYS = (
    "python_version",
    "distro_version",
    "distro_name",
    "postgres_version",
    "odoo_version",
    "odoo_requirements_hash",
    "arch",
    "venv_mode",
)

# importlib module names checked after venv activation (early Odoo bootstrap deps)
VENV_IMPORT_SMOKE_MODULES = (
    "babel",
    "decorator",
    "lxml",
    "passlib",
    "psutil",
    "werkzeug",
)

VENV_EXTRAS_LOCK_BASENAME = ".extras.lock"
VENV_EXTRAS_REQUIREMENTS_BASENAME = ".extras-requirements.txt"

# Prefer uv when present (auto); force pip; or require uv (fail if missing).
ODPM_VENV_INSTALLER_ENV = "ODPM_VENV_INSTALLER"
VENV_INSTALLER_AUTO = "auto"
VENV_INSTALLER_UV = "uv"
VENV_INSTALLER_PIP = "pip"
VENV_INSTALLER_VALUES = (
    VENV_INSTALLER_AUTO,
    VENV_INSTALLER_UV,
    VENV_INSTALLER_PIP,
)

# Installed with Odoo requirements even when absent from odoo/requirements.txt.
ODOO_VENV_IMPLICIT_PACKAGES = (
    "decorator",
)

# Odoo 20.0 requirements still select gevent==24.11.1 for python_version >= 3.13
# (no 3.14 upper bound). That sdist fails to build on 3.14 (_PyLong_AsByteArray).
# Override until upstream adds a Resolute/3.14 gevent pin; 26.9.0 ships cp314 wheels.
GEVENT_PACKAGE_FOR_PYTHON_314 = "gevent==26.9.0"

# Odoo pins libsass==0.22.0; its setup.py fails on 3.14 (ast.Constant has no .s) before
# any compile. 0.23.0 ships abi3 wheels on amd64 and a fixed sdist for arm64 (needs
# build-essential in the Debian base image — already present in all profiles).
LIBSASS_PACKAGE_FOR_PYTHON_314 = "libsass==0.23.0"
