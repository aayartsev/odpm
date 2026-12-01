"""Typing backports for in-container Python 3.7 (Odoo 11)."""

from __future__ import annotations

import sys
import types
import typing
import unittest


class TypingBackportsTests(unittest.TestCase):
    def test_ensure_copies_missing_names_from_typing_extensions(self):
        from dev_project.compat.typing_backports import ensure_typing_backports

        names = ("Literal", "Protocol", "TypedDict", "runtime_checkable")
        saved = {name: getattr(typing, name) for name in names}
        real_te = sys.modules.get("typing_extensions")
        fake = types.ModuleType("typing_extensions")
        for name in names:
            setattr(fake, name, object())
            delattr(typing, name)
        try:
            sys.modules["typing_extensions"] = fake
            self.assertFalse(hasattr(typing, "Literal"))
            with self.assertRaises(ImportError):
                exec("from typing import Literal", {})

            ensure_typing_backports()

            for name in names:
                self.assertIs(getattr(typing, name), getattr(fake, name), msg=name)
            from typing import Literal, Protocol, TypedDict, runtime_checkable

            self.assertIs(Literal, typing.Literal)
            self.assertIs(Protocol, typing.Protocol)
            self.assertIs(TypedDict, typing.TypedDict)
            self.assertIs(runtime_checkable, typing.runtime_checkable)
        finally:
            for name, value in saved.items():
                setattr(typing, name, value)
            if real_te is None:
                sys.modules.pop("typing_extensions", None)
            else:
                sys.modules["typing_extensions"] = real_te

    def test_ensure_is_idempotent_when_already_present(self):
        from dev_project.compat.typing_backports import ensure_typing_backports

        before = typing.Literal
        ensure_typing_backports()
        ensure_typing_backports()
        self.assertIs(typing.Literal, before)

    def test_database_schema_imports_after_backport(self):
        """Regression for the Odoo 11 container traceback on Literal."""
        from dev_project.compat.typing_backports import ensure_typing_backports

        ensure_typing_backports()
        from typing import Literal as _Lit  # noqa: F401
        from dev_project.database import schema as schema_mod

        self.assertEqual(schema_mod.DATABASE_ENGINE_POSTGRES, "postgres")


if __name__ == "__main__":
    unittest.main()
