"""Tests for EOL Debian apt archive rewrite in base Dockerfiles."""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from dev_project import constants
from dev_project.apt_archive import debian_apt_archive_sources_setup
from dev_project.project_env.templates import render_dockerfile_content


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class DebianAptArchiveSnippetTests(unittest.TestCase):
    def test_template_file_has_mirror_placeholders(self):
        path = (
            PROJECT_ROOT
            / "dev_project"
            / "templates"
            / "apt_archive_sources_setup.dockerfile"
        )
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("{DEBIAN_APT_ARCHIVE_MIRROR}", text)
        self.assertIn("{DEBIAN_APT_ARCHIVE_SECURITY_MIRROR}", text)
        self.assertIn("RUN set -eux", text)

    def test_debian_11_rewrites_to_archive(self):
        snippet = debian_apt_archive_sources_setup("debian", "11")
        self.assertIn("archive.debian.org/debian", snippet)
        self.assertIn("archive.debian.org/debian-security", snippet)
        self.assertIn("Acquire::Check-Valid-Until", snippet)
        self.assertTrue(snippet.startswith("RUN "))
        self.assertTrue(snippet.endswith("\n"))
        self.assertNotIn("{DEBIAN_APT_ARCHIVE_MIRROR}", snippet)

    def test_debian_12_and_13_empty(self):
        self.assertEqual(debian_apt_archive_sources_setup("debian", "12"), "")
        self.assertEqual(debian_apt_archive_sources_setup("debian", "13"), "")

    def test_non_debian_empty(self):
        self.assertEqual(debian_apt_archive_sources_setup("ubuntu", "11"), "")

    def test_archive_versions_constant_lists_bullseye(self):
        self.assertIn("11", constants.DEBIAN_APT_ARCHIVE_VERSIONS)


class DockerfileAptArchiveRenderTests(unittest.TestCase):
    def _host_ctx(self, distro_version: str, template_name: str) -> MagicMock:
        template_path = (
            PROJECT_ROOT / "dev_project" / "templates" / template_name
        )
        policy = MagicMock()
        policy.runtime_unix_uid.return_value = 1000
        policy.runtime_unix_gid.return_value = 1000
        policy.runtime_unix_user.return_value = "odoo"
        policy.runtime_unix_password.return_value = "secret"
        host_ctx = MagicMock()
        host_ctx.policy = policy
        host_ctx.project_settings = SimpleNamespace(
            arch="amd64",
            python_version="3.7" if distro_version == "11" else "3.12",
            distro_name="debian",
            distro_version=distro_version,
            distro_version_codename=constants.DISTRO_INFO["debian"][distro_version],
        )
        host_ctx.docker_layout = SimpleNamespace(
            project_dockerfile_template_path=str(template_path),
        )
        return host_ctx

    def test_rendered_debian_11_uses_archive(self):
        text = render_dockerfile_content(self._host_ctx("11", "debian_11_dockerfile"))
        self.assertIn("archive.debian.org", text)
        self.assertNotIn("{APT_SOURCES_SETUP}", text)
        self.assertNotIn("install -t bullseye sudo", text)

    def test_rendered_debian_12_skips_archive(self):
        text = render_dockerfile_content(
            self._host_ctx("12", "debian_12_dockerfile")
        )
        self.assertNotIn("archive.debian.org", text)
        self.assertNotIn("{APT_SOURCES_SETUP}", text)


if __name__ == "__main__":
    unittest.main()
