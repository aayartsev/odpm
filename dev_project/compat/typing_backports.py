"""Backport typing symbols used by odpm onto ``typing`` for Python < 3.8.

Host odpm requires Python ≥ 3.10, but Odoo 11 base images still run the
mounted ``dev_project`` package under Python 3.7. Symbols such as ``Literal``
and ``Protocol`` live only in ``typing_extensions`` there; package modules
import them from ``typing``. Call :func:`ensure_typing_backports` before those
imports (``dev_project.__init__`` does this for all entrypoints).
"""

from __future__ import annotations

import typing

_BACKPORT_NAMES = (
    "Literal",
    "Protocol",
    "TypedDict",
    "runtime_checkable",
)


def ensure_typing_backports() -> None:
    """Copy missing 3.8+ typing APIs from ``typing_extensions`` onto ``typing``."""
    missing = [name for name in _BACKPORT_NAMES if not hasattr(typing, name)]
    if not missing:
        return
    try:
        import typing_extensions as te
    except ImportError as exc:  # pragma: no cover - image must install the package
        raise ImportError(
            "Python < 3.8 needs typing_extensions for odpm inside the container "
            f"(missing from typing: {', '.join(missing)})"
        ) from exc
    for name in missing:
        setattr(typing, name, getattr(te, name))
