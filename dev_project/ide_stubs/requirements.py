"""Pip requirement normalization for Odoo core type stubs (IDE / Pylance)."""

from __future__ import annotations

import re

from .. import constants

_VERSIONED_STUBS_NAME = re.compile(r"^odoo\d+-stubs$")

# odoo-ide/odoo-stubs setup.py ``name=`` by major. 16.0 still publishes
# ``odoo15-stubs`` (upstream typo); 17+ use ``odoo-stubs``.
_ODOO_STUBS_DIST_NAME_OVERRIDES = {
    16: "odoo15-stubs",
}


def _package_name(requirement: str) -> str:
    spec = requirement.split(";", 1)[0].strip()
    if " @ " in spec:
        spec = spec.split(" @ ", 1)[0]
    for separator in ("==", ">=", "<=", "!=", "~=", ">", "<", "["):
        if separator in spec:
            spec = spec.split(separator, 1)[0]
    return spec.strip().lower().replace("_", "-")


def is_odoo_stubs_requirement(requirement: str) -> bool:
    text = requirement.strip()
    if constants.ODOO_STUBS_GIT_REPO.rstrip("/") in text.replace("git+", ""):
        return True
    if text.startswith("git+") and "odoo-stubs" in text:
        return True
    normalized = _package_name(requirement)
    if normalized in {
        name.replace("_", "-") for name in constants.ODOO_STUBS_PACKAGE_NAMES
    }:
        return True
    return bool(_VERSIONED_STUBS_NAME.match(normalized))


def odoo_stubs_git_branch(odoo_version: str) -> str | None:
    """Return odoo-ide/odoo-stubs git branch for *odoo_version*, or None when not needed."""
    text = str(odoo_version).strip()
    if not text:
        return None
    major_text = text.split(".", 1)[0]
    try:
        major = int(major_text)
    except ValueError:
        return None
    if major >= constants.ODOO_STUBS_MIN_ODOO_MAJOR_WITH_BUILTIN_TYPING:
        return None
    return f"{major}.0"


def odoo_stubs_distribution_name(odoo_version: str) -> str | None:
    """PyPI/setuptools distribution name published on the stubs branch for *odoo_version*."""
    branch = odoo_stubs_git_branch(odoo_version)
    if not branch:
        return None
    major = int(branch.split(".", 1)[0])
    if major in _ODOO_STUBS_DIST_NAME_OVERRIDES:
        return _ODOO_STUBS_DIST_NAME_OVERRIDES[major]
    if major < 17:
        return f"odoo{major}-stubs"
    return "odoo-stubs"


def odoo_stubs_pip_requirement(odoo_version: str) -> str | None:
    """Pip requirement for stubs of *odoo_version*.

    PEP 508 ``{dist} @ git+…@branch`` must use the distribution name from that
    branch's setup.py (``odoo11-stubs``, …, ``odoo-stubs``). A bare ``git+``
    URL installs, but extras lock parsing via ``packaging.Requirement`` rejects it.
    """
    branch = odoo_stubs_git_branch(odoo_version)
    dist_name = odoo_stubs_distribution_name(odoo_version)
    if not branch or not dist_name:
        return None
    return f"{dist_name} @ git+{constants.ODOO_STUBS_GIT_REPO}@{branch}"


def normalize_odoo_stubs_requirements(
    requirements_txt: list[str],
    *,
    odoo_version: str,
    install_odoo_stubs: bool,
) -> list[str]:
    cleaned = [req.strip() for req in requirements_txt if req and req.strip()]
    cleaned = [req for req in cleaned if not is_odoo_stubs_requirement(req)]
    if not install_odoo_stubs:
        return cleaned
    pip_req = odoo_stubs_pip_requirement(odoo_version)
    if not pip_req:
        return cleaned
    return cleaned + [pip_req]
