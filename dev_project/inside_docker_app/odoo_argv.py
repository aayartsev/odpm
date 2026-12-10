"""Helpers for the odoo-bin argv passed to the container command."""

from __future__ import annotations

_CONFIG_FLAGS = ("-c", "--config")


def database_name_from_odoo_argv(argv: list[str]) -> str | None:
    """Last ``-d`` / ``--database`` on the container command, if it has a name."""
    name: str | None = None
    index = 0
    while index < len(argv):
        token = argv[index]
        if token.startswith("--database="):
            value = token.split("=", 1)[1].strip()
            if value:
                name = value
            index += 1
            continue
        if token in ("-d", "--database"):
            if index + 1 < len(argv):
                value = argv[index + 1].strip()
                if value and not value.startswith("-"):
                    name = value
                    index += 2
                    continue
            index += 1
            continue
        index += 1
    return name


def replace_config_arg(argv: list[str], path: str) -> list[str]:
    """Point every ``-c`` / ``--config`` at *path*; add one after odoo-bin when absent."""
    if not argv:
        return argv
    result: list[str] = []
    replaced = False
    index = 0
    while index < len(argv):
        token = argv[index]
        if token in _CONFIG_FLAGS:
            result.extend([token, path])
            replaced = True
            index += 2
            continue
        if token.startswith("--config="):
            result.append(f"--config={path}")
            replaced = True
            index += 1
            continue
        result.append(token)
        index += 1
    if not replaced:
        result[1:1] = ["-c", path]
    return result
