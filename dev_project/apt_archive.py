"""Apt sources rewrite for Debian releases that live only on archive.debian.org."""

from __future__ import annotations

from pathlib import Path

from . import constants

_APT_ARCHIVE_SOURCES_TEMPLATE = (
    Path(__file__).resolve().parent / "templates" / "apt_archive_sources_setup.dockerfile"
)


def debian_apt_archive_sources_setup(distro_name: str, distro_version: str) -> str:
    """Return a Dockerfile ``RUN`` that points apt at the Debian archive, or ``\"\"``.

    Versions listed in ``DEBIAN_APT_ARCHIVE_VERSIONS`` no longer have complete
    pools on live mirrors (indexes may still resolve while ``.deb`` files 404).
    Adding a version there is an intentional maintainer step at EOL.
    """
    if distro_name != "debian":
        return ""
    if distro_version not in constants.DEBIAN_APT_ARCHIVE_VERSIONS:
        return ""

    mirror = constants.DEBIAN_APT_ARCHIVE_MIRROR.rstrip("/")
    security = constants.DEBIAN_APT_ARCHIVE_SECURITY_MIRROR.rstrip("/")
    text = _APT_ARCHIVE_SOURCES_TEMPLATE.read_text(encoding="utf-8").format(
        DEBIAN_APT_ARCHIVE_MIRROR=mirror,
        DEBIAN_APT_ARCHIVE_SECURITY_MIRROR=security,
    )
    # Drop comment-only header lines so the injected block starts at RUN.
    lines = [
        line
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    snippet = "\n".join(lines)
    return snippet if snippet.endswith("\n") else f"{snippet}\n"
