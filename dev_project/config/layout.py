"""Docker layout and policy side-effects during AssembledProject bootstrap."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .. import constants
from ..dev_mode import dev_mode_disabled
from ..dockerfile_profiles import resolve_dockerfile_template_name
from ..logging import get_module_logger
from ..debugger.constants import (
    DEBUGGER_BACKEND_PYDEVD_CONNECT,
    ODPM_IDE_NONE,
    ODPM_IDE_VSCODE,
)
from ..debugger import is_debugger_requirement
from ..ide_stubs import is_odoo_stubs_requirement
from .state import DockerLayoutState, ProjectSettingsState

if TYPE_CHECKING:
    from .config import AssembledProject
from ..errors import ConfigError
from ..translations import _
from .bootstrap_phases import normalize_project_requirements


_logger = get_module_logger(__name__)


def validate_distro(config: AssembledProject) -> None:
    """Fail fast when base-image distro is not supported (debian only)."""

    distro_name = config.project_settings.distro_name
    distro_version = config.project_settings.distro_version
    versions = constants.DISTRO_INFO.get(distro_name)
    if versions is None or distro_version not in versions:
        supported = ", ".join(
            f"{name}/{ver}"
            for name, vers in sorted(constants.DISTRO_INFO.items())
            for ver in sorted(vers)
        )
        raise ConfigError(
            _(
                "Unsupported base image distro {DISTRO_NAME}/{DISTRO_VERSION}; "
                "only debian is supported ({SUPPORTED}). "
                "Change distro_name/distro_version in odpm.json (or --distro-name/--distro-version)."
            ).format(
                DISTRO_NAME=distro_name,
                DISTRO_VERSION=distro_version,
                SUPPORTED=supported,
            )
        )


def apply_policy_and_layout(config: AssembledProject) -> None:

    validate_distro(config)
    original_requirements_txt = list(config.project_settings.requirements_txt)
    normalized_requirements = normalize_project_requirements(
        config, config.project_settings.requirements_txt
    )
    arch = config._raw_odpm_json.get("arch", constants.ARCH)
    if arch == "auto":
        arch = constants.ARCH

    dockerfile_template_name = resolve_dockerfile_template_name(
        config.program_dir,
        config.project_settings.distro_name,
        config.project_settings.distro_version,
        config.policy.base_image_profile,
    )
    project_dockerfile_template_path = os.path.join(
        config.pd_manager.project_path,
        os.path.join(
            constants.PROJECT_SERVICE_DIRECTORY, dockerfile_template_name
        ),
    )
    config._bootstrap_ctx.deprecated.check_file_for_deprecated_words(
        project_dockerfile_template_path
    )
    if config.pd_manager.sync_templates:
        config.pd_manager.rebuild_dockerfile_template(
            docker_template_filename=dockerfile_template_name
        )

    project_dockerignore_template_path = os.path.join(
        config.pd_manager.project_path,
        constants.PROJECT_DOCKERIGNORE_TEMPLATE_FILE_RELATIVE_PATH,
    )
    if config.pd_manager.sync_templates:
        config.pd_manager.rebuild_dockerignore_template()

    config._project = ProjectSettingsState(
        odoo_version=config.project_settings.odoo_version,
        python_version=config.project_settings.python_version,
        distro_version=config.project_settings.distro_version,
        distro_name=config.project_settings.distro_name,
        postgres_version=config.project_settings.postgres_version,
        distro_version_codename=config.project_settings.distro_version_codename,
        dependencies=config.project_settings.dependencies,
        requirements_txt=normalized_requirements,
        odoo_build_date=config.project_settings.odoo_build_date,
        odoo_git_link=config.project_settings.odoo_git_link,
        platform_name=config.project_settings.platform_name,
        project_odpm_version=config.project_settings.project_odpm_version,
        arch=arch,
    )
    config._docker = DockerLayoutState(
        dockerfile_template_name=dockerfile_template_name,
        project_dockerfile_template_path=project_dockerfile_template_path,
        project_dockerignore_template_path=project_dockerignore_template_path,
    )
    if any(is_debugger_requirement(req) for req in original_requirements_txt):
        if not config.policy.install_debugpy:
            _logger.warning(
                "debugger packages are forbidden in scenario %s and will not be installed",
                config.policy.scenario,
            )
        else:
            normalized_debugger = [
                req
                for req in normalized_requirements
                if is_debugger_requirement(req)
            ]
            if normalized_debugger:
                _logger.info(
                    "debugger requirement normalized for scenario %s: %s",
                    config.policy.scenario,
                    normalized_debugger[0],
                )

    if any(is_odoo_stubs_requirement(req) for req in original_requirements_txt):
        if not config.policy.install_odoo_stubs:
            _logger.warning(
                "odoo-stubs is forbidden in scenario %s and will not be installed",
                config.policy.scenario,
            )
        else:
            normalized_stubs = [
                req
                for req in normalized_requirements
                if is_odoo_stubs_requirement(req)
            ]
            if normalized_stubs:
                _logger.info(
                    "odoo-stubs requirement normalized for scenario %s: %s",
                    config.policy.scenario,
                    normalized_stubs[0],
                )
            elif config.policy.install_odoo_stubs:
                _logger.info(
                    "odoo-stubs skipped for scenario %s (Odoo %s has built-in typing or unsupported version)",
                    config.policy.scenario,
                    config.project_settings.odoo_version,
                )

    if (
        not dev_mode_disabled(config.user_settings.dev_mode)
        and not config.policy.apply_dev_mode
    ):
        _logger.warning(
            "dev_mode is ignored in scenario %s",
            config.policy.scenario,
        )

    if (
        config.user_env.debugger_backend == DEBUGGER_BACKEND_PYDEVD_CONNECT
        and config.user_env.odpm_ide == ODPM_IDE_VSCODE
    ):
        _logger.warning(
            "ODPM_DEBUGGER_BACKEND=pydevd_connect is incompatible with ODPM_IDE=vscode; "
            "use ODPM_IDE=pycharm or both"
        )

    if (
        config.user_env.debugger_backend == DEBUGGER_BACKEND_PYDEVD_CONNECT
        and config.user_env.odpm_ide == ODPM_IDE_NONE
    ):
        _logger.warning(
            "ODPM_DEBUGGER_BACKEND=pydevd_connect with ODPM_IDE=none; "
            "set ODPM_IDE=pycharm or both to generate Debug Server XML"
        )

    ctx = config._bootstrap_ctx
    ctx.paths.apply_image_names()
    ctx.paths.apply_docker_layout()
    ctx.paths.apply_developing_project_docker_path()
    ctx.odoo_conf.populate_addons_paths()

    config.docker_layout.odoo_config_data = {}
    ctx.paths.apply_symlink_sources()
