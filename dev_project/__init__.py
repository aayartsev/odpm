"""odpm package.

On Odoo 11 containers the same tree runs under Python 3.7: patch ``typing``
before any submodule does ``from typing import Literal``.
"""

from .compat.typing_backports import ensure_typing_backports

ensure_typing_backports()
