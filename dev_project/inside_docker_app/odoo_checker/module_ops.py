"""Install and update modules of a ready tenant database through the Odoo ORM.

Uses ``ir.module.module`` ``button_immediate_install`` / ``_upgrade``: the
registry loading internals with module lists changed between Odoo 16 and 20.
Those buttons refuse to run while a cron job holds ``ir_cron`` rows, so the
lock is taken first on the same cursor, waiting up to *lock_timeout* seconds.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable
from typing import Any

_SUPERUSER_ID = 1


class OdooModuleOps:
    def __init__(self, odoo: Any, db_name: str, *, lock_timeout: int) -> None:
        self.odoo = odoo
        self.db_name = db_name
        self.lock_timeout = lock_timeout

    def _registry_class(self) -> Any:
        registry_module = getattr(getattr(self.odoo, "modules", None), "registry", None)
        registry_class = getattr(registry_module, "Registry", None)
        if registry_class is None:
            registry_class = importlib.import_module(
                f"{self.odoo.__name__}.orm.registry"
            ).Registry
        return registry_class

    def _run(self, action: Any) -> Any:
        # A fresh registry without update mode: after in-place initialization
        # the buttons need ``registry.ready`` and refuse an ``_init`` one.
        registry = self._registry_class().new(self.db_name)
        with registry.cursor() as cr:
            env = self.odoo.api.Environment(cr, _SUPERUSER_ID, {})
            return action(env)

    def lock_cron(self, cr: Any) -> None:
        cr.execute(
            "SELECT set_config('lock_timeout', %s, true)", (f"{self.lock_timeout}s",)
        )
        cr.execute("SELECT 1 FROM ir_cron FOR UPDATE")

    def installed_modules(self) -> set[str]:
        def action(env: Any) -> set[str]:
            modules = env["ir.module.module"].search([("state", "=", "installed")])
            return set(modules.mapped("name"))

        return self._run(action)

    def install(self, names: Iterable[str]) -> None:
        names = list(names)

        def action(env: Any) -> None:
            self.lock_cron(env.cr)
            module_model = env["ir.module.module"]
            module_model.update_list()
            module_model.search([("name", "in", names)]).button_immediate_install()

        self._run(action)

    def upgrade(self, names: Iterable[str] | None) -> None:
        """Upgrade *names*; ``None`` upgrades every installed module."""
        names = None if names is None else list(names)

        def action(env: Any) -> None:
            self.lock_cron(env.cr)
            module_model = env["ir.module.module"]
            module_model.update_list()
            domain = (
                [("state", "=", "installed")]
                if names is None
                else [("name", "in", names), ("state", "=", "installed")]
            )
            module_model.search(domain).button_immediate_upgrade()

        self._run(action)
