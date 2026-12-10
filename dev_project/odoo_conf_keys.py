"""odoo.conf options odpm manages itself, per scenario (ADR-022, ADR-031).

Kept outside ``dev_project.manifest`` so the container can import it without
the manifest package dependencies (jsonschema).
"""

from __future__ import annotations

from . import constants

ODOO_CONF_GLOBAL_FROZEN_KEYS = frozenset({
    "addons_path",
    "data_dir",
    "admin_passwd",
    "http_port",
})

ODOO_CONF_SCENARIO_FROZEN_KEYS = frozenset({
    "db_host",
    "db_port",
    "db_user",
    "db_password",
})

# Cluster pods serve exactly one tenant database passed with ``-d``: a non-empty
# dbfilter makes Odoo list databases via the ``postgres`` database, and
# ``db_system`` is pointed at the tenant database on Odoo 20+.
ODOO_CONF_CLUSTER_FROZEN_KEYS = frozenset({
    "list_db",
    "dbfilter",
    "db_system",
})


def frozen_keys_for_scenario(scenario: str) -> frozenset[str]:
    """Return keys that must not appear in ``odoo_conf.options`` for *scenario*."""
    name = (scenario or "").strip() or constants.DEFAULT_ODPM_SCENARIO
    if name == constants.CI_SCENARIO:
        return ODOO_CONF_GLOBAL_FROZEN_KEYS
    if name == constants.CLUSTER_SCENARIO:
        return (
            ODOO_CONF_GLOBAL_FROZEN_KEYS
            | ODOO_CONF_SCENARIO_FROZEN_KEYS
            | ODOO_CONF_CLUSTER_FROZEN_KEYS
        )
    return ODOO_CONF_GLOBAL_FROZEN_KEYS | ODOO_CONF_SCENARIO_FROZEN_KEYS
