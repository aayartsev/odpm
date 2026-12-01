"""Guard Odoo 11 (Python 3.7) container imports against runtime ``X | Y`` annotations."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INSIDE_DOCKER = PROJECT_ROOT / "dev_project" / "inside_docker_app"
FUTURE = "from __future__ import annotations"


def _uses_bitwise_or_in_annotations(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in (
                list(node.args.args)
                + list(node.args.kwonlyargs)
                + list(node.args.posonlyargs)
            ):
                if arg.annotation and _contains_bitor(arg.annotation):
                    return True
            if node.args.vararg and node.args.vararg.annotation:
                if _contains_bitor(node.args.vararg.annotation):
                    return True
            if node.args.kwarg and node.args.kwarg.annotation:
                if _contains_bitor(node.args.kwarg.annotation):
                    return True
            if node.returns and _contains_bitor(node.returns):
                return True
        if isinstance(node, ast.AnnAssign) and node.annotation:
            if _contains_bitor(node.annotation):
                return True
    return False


def _contains_bitor(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.BinOp) and isinstance(child.op, ast.BitOr):
            return True
    return False


class InsideDockerFutureAnnotationsTests(unittest.TestCase):
    def test_modules_with_pep604_annotations_postpone_evaluation(self):
        """Without future annotations, ``int | None`` raises TypeError on Python 3.7."""
        offenders: list[str] = []
        for path in sorted(INSIDE_DOCKER.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            if not _uses_bitwise_or_in_annotations(tree):
                continue
            if FUTURE not in source:
                offenders.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            offenders,
            [],
            msg="add 'from __future__ import annotations' for Python 3.7 containers",
        )

    def test_run_odoo_import_chain_loads(self):
        """Smoke: same entry modules the Odoo 11 container imports at start."""
        from dev_project.compat.typing_backports import ensure_typing_backports

        ensure_typing_backports()
        # Import order mirrors run_odoo.py after typing backports.
        from dev_project.inside_docker_app import container_bootstrap  # noqa: F401
        from dev_project.inside_docker_app.odoo_checker import postgres_waiter
        from dev_project.inside_docker_app import check_virtualenv  # noqa: F401

        self.assertTrue(
            hasattr(postgres_waiter.PostgresWaiter, "verify_postgres_credentials")
        )


if __name__ == "__main__":
    unittest.main()
