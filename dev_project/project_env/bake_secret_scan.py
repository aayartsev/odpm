"""Refuse to bake a cluster image whose build context contains known secret values."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Any

from .. import constants
from ..config.transforms.secret_refs import load_secrets_map
from ..errors import ConfigError
from ..translations import _

MIN_SECRET_LENGTH = 8
_MAX_SCANNED_FILE_BYTES = 10 * 1024 * 1024
_ENV_SECRET_KEY_MARKERS = ("PASS", "SECRET", "TOKEN")
_DEFAULT_VALUES = frozenset(
    {
        constants.POSTGRES_ODOO_PASS,
        constants.DEFAULT_DB_CREATION_DATA_DB_DEFAULT_ADMIN_PASSWORD,
    }
)


def _env_file_secret_values(project_dir: str) -> list[str]:
    path = os.path.join(project_dir, constants.ENV_FILE_NAME)
    if not os.path.isfile(path):
        return []
    values: list[str] = []
    with open(path, encoding="utf-8", errors="replace") as reader:
        for line in reader:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            if any(marker in key.upper() for marker in _ENV_SECRET_KEY_MARKERS):
                values.append(value.strip().strip("'\""))
    return values


def _user_settings_secret_values(user_settings: Any) -> list[str]:
    values = [str(getattr(user_settings, "db_manager_password", "") or "")]
    creation = getattr(user_settings, "db_creation_data", None)
    if isinstance(creation, Mapping):
        values.append(str(creation.get("db_default_admin_password") or ""))
    return values


def significant_secret_values(values: Iterable[str]) -> set[str]:
    """Values long enough and not odpm defaults (avoid matching ``odoo`` everywhere)."""
    return {
        value
        for value in values
        if isinstance(value, str)
        and len(value) >= MIN_SECRET_LENGTH
        and value not in _DEFAULT_VALUES
    }


def collect_bake_secret_values(project_dir: str, user_settings: Any) -> set[str]:
    candidates: list[str] = list(load_secrets_map(project_dir).values())
    candidates.extend(_env_file_secret_values(project_dir))
    candidates.extend(_user_settings_secret_values(user_settings))
    return significant_secret_values(candidates)


def find_secret_in_context(context_dir: str, values: set[str]) -> str | None:
    """Return the relative path of the first file containing a secret value."""
    if not values:
        return None
    needles = [value.encode("utf-8") for value in values]
    for root, _dirs, files in os.walk(context_dir):
        for name in sorted(files):
            path = os.path.join(root, name)
            try:
                if os.path.getsize(path) > _MAX_SCANNED_FILE_BYTES:
                    continue
                with open(path, "rb") as reader:
                    data = reader.read()
            except OSError:
                continue
            if any(needle in data for needle in needles):
                return os.path.relpath(path, context_dir)
    return None


def ensure_context_has_no_secrets(
    context_dir: str, project_dir: str, user_settings: Any
) -> None:
    found = find_secret_in_context(
        context_dir, collect_bake_secret_values(project_dir, user_settings)
    )
    if found is None:
        return
    raise ConfigError(
        _(
            "Cluster image build context contains a secret value in {PATH}; "
            "the cluster image must not contain passwords. Remove it from the "
            "project sources or pass it to the pod via environment or a file."
        ).format(PATH=found)
    )
