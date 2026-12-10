from __future__ import annotations

import os
import pathlib
from typing import TYPE_CHECKING

from .. import constants
from ..database.postgres_paths import postgres_local_storage_relpath

if TYPE_CHECKING:
    from .config import AssembledProject


class ConfigPaths:
    def __init__(self, config: AssembledProject) -> None:
        self.config = config

    def get_postgres_data_local_storage_path(self) -> str:
        rel = postgres_local_storage_relpath(
            self.config.project_settings.postgres_version
        )
        postgres_data_local_storage_path = os.path.join(
            self.config.pd_manager.project_path, rel
        )
        if not os.path.exists(postgres_data_local_storage_path):
            pathlib.Path(postgres_data_local_storage_path).mkdir(
                parents=True, exist_ok=True
            )
        return postgres_data_local_storage_path

    def get_odoo_ci_image_name(self) -> str:
        image_tag = getattr(self.config.arguments, "image_tag", None)
        if image_tag:
            return image_tag.strip()
        version_label = str(self.config.project_settings.odoo_version).replace(".", "-")
        suffix = "cluster" if self.config.policy.is_cluster() else "ci"
        return f"{self.config.project_settings.platform_name}-{version_label}-{suffix}:latest"

    def local_base_image_name(self) -> str:
        """Unprefixed local base image name (docker default tag target)."""
        profile = self.config.policy.base_image_profile
        return (
            f"odoo-{self.config.project_settings.arch}-python-"
            f"{self.config.project_settings.python_version}-"
            f"{self.config.project_settings.distro_name}-"
            f"{self.config.project_settings.distro_version.replace('.', '')}-{profile}"
        )

    def resolve_base_image_ref(self, *, registry: str | None = None) -> str:
        """Return base image ref for build ``-t`` / Kaniko ``--destination`` / Dockerfile FROM.

        Without *registry*: local name (docker backend).
        With *registry*: ``{registry}/{local}:{tag}`` (kaniko always-push).
        """
        local = self.local_base_image_name()
        if not registry:
            return local
        prefix = registry.strip().rstrip("/")
        tag = constants.DEFAULT_BASE_IMAGE_TAG
        return f"{prefix}/{local}:{tag}"

    def apply_image_names(self) -> None:
        docker = self.config.docker_layout
        docker.odoo_image_name = self.local_base_image_name()
        docker.odoo_ci_image_name = self.get_odoo_ci_image_name()
        docker.ci_build_context_dir = os.path.join(
            self.config.project_dir, constants.CI_BUILD_CONTEXT_DIR
        )

    def apply_docker_layout(self) -> None:
        runtime_user = self.config.policy.runtime_unix_user()
        docker = self.config.docker_layout
        docker.docker_project_dir = str(
            pathlib.PurePosixPath("/home", runtime_user)
        )
        docker.docker_dev_project_dir = str(
            pathlib.PurePosixPath(docker.docker_project_dir, constants.DEV_PROJECT_DIR)
        )
        docker.docker_inside_app = str(
            pathlib.PurePosixPath(docker.docker_dev_project_dir, "inside_docker_app")
        )
        docker.docker_odoo_dir = str(
            pathlib.PurePosixPath(
                docker.docker_project_dir, self.config.project_settings.platform_name
            )
        )
        docker.docker_extra_addons = str(
            pathlib.PurePosixPath(docker.docker_project_dir, "extra-addons")
        )
        docker.path_odoo_conf = os.path.join(
            self.config.project_dir, constants.ODOO_CONF_NAME
        )
        docker.docker_path_odoo_conf = str(
            pathlib.PurePosixPath(docker.docker_project_dir, constants.ODOO_CONF_NAME)
        )
        docker.docker_venv_dir = str(
            pathlib.PurePosixPath(docker.docker_project_dir, constants.VENV_DIR_NAME)
        )
        docker.docker_backups_dir = str(
            pathlib.PurePosixPath(docker.docker_project_dir, "backups")
        )
        docker.docker_temp_tests_dir = str(pathlib.PurePosixPath("/tmp", "odoo_tests"))
        docker.venv_dir = os.path.join(self.config.project_dir, constants.VENV_DIR_NAME)
        docker.dir_for_odoo_container_home = os.path.join(
            self.config.project_dir, "data/odoo", f"home/{runtime_user}"
        )
        os.makedirs(docker.dir_for_odoo_container_home, exist_ok=True)
        for subdir in (".cache", ".local"):
            os.makedirs(
                os.path.join(docker.dir_for_odoo_container_home, subdir),
                exist_ok=True,
            )
        docker.dependencies_dir = os.path.join(
            self.config.project_dir, constants.DEPENDENCIES_DIR
        )
        docker.service_sources_dir = os.path.join(
            self.config.project_dir, constants.SERVICE_SOURCES_DIR
        )
        docker.odoo_tests_dir = os.path.join(
            self.config.project_dir, "data/odoo", "tmp/odoo_tests"
        )
        docker.compose_file_version = constants.DOCKER_COMPOSE_DEFAULT_FILE_VERSION
        docker.docker_compose_command = constants.DEFAULT_DOCKER_COMPOSE_COMMAND

    def apply_developing_project_docker_path(self) -> None:
        if not self.config.developing_project:
            return
        docker = self.config.docker_layout
        if (
            self.config.developing_project.project_data.project_type
            == constants.TYPE_PROJECT_MODULE
        ):
            docker.docker_odoo_project_dir_path = str(
                pathlib.PurePosixPath(
                    docker.docker_extra_addons,
                    self.config.developing_project.project_data.name,
                    self.config.developing_project.project_data.git_name,
                )
            )
        if (
            self.config.developing_project.project_data.project_type
            == constants.TYPE_PROJECT_PROJECT
        ):
            docker.docker_odoo_project_dir_path = str(
                pathlib.PurePosixPath(
                    docker.docker_extra_addons,
                    self.config.developing_project.project_data.name,
                )
            )

    def apply_symlink_sources(self) -> None:
        self.config.docker_layout.list_for_symlinks = [
            self.config.user_env.backups,
            self.config.odoo_src_dir,
            self.config.developing_project_dir_path,
            self.config.repo_odpm_json,
        ]
