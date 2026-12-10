"""Project template prepare steps."""

from __future__ import annotations

from .. import constants
from ..config.odoo_conf import (
    odoo_conf_db_host_mismatch,
    odoo_conf_on_disk_needs_regeneration,
)
from ..manifest.odoo_conf_policy import ci_manifest_db_override
from ..plan.core import (
    PlanStep,
    dockerfile_template_relative_host,
    project_template_needs_upgrade,
)
from ..plan.l10n import plan_msg
from ..project_env.base_image_identity import base_image_identity_matches_host
from ..project_env.templates import dockerfile_on_disk_needs_regeneration
from .helpers import make_plan_step
from .types import PrepareContext


def evaluate_template_dockerfile(ctx: PrepareContext) -> PlanStep:
    description = plan_msg("Regenerate project Dockerfile from odpm template")
    if not base_image_identity_matches_host(ctx.host_ctx):
        return make_plan_step(
            "template.dockerfile",
            description,
            "update",
            True,
            plan_msg("base image identity mismatch"),
        )
    if project_template_needs_upgrade(
        ctx.host_ctx.project_dir,
        dockerfile_template_relative_host(ctx.host_ctx),
        constants.DOCKERFILE_TEMPLATE_MARKERS,
    ):
        return make_plan_step(
            "template.dockerfile",
            description,
            "update",
            True,
            plan_msg("dockerfile template stale"),
        )
    if dockerfile_on_disk_needs_regeneration(ctx.host_ctx):
        return make_plan_step(
            "template.dockerfile",
            description,
            "update",
            True,
            plan_msg("dockerfile out of sync with .odpm template"),
        )
    return make_plan_step(
        "template.dockerfile",
        description,
        "noop",
        True,
        plan_msg("dockerfile template up to date"),
    )


def evaluate_template_dockerignore(ctx: PrepareContext) -> PlanStep:
    description = plan_msg("Regenerate root .dockerignore from .odpm/dockerignore")
    if project_template_needs_upgrade(
        ctx.host_ctx.project_dir,
        constants.PROJECT_DOCKERIGNORE_TEMPLATE_FILE_RELATIVE_PATH,
        constants.DOCKERIGNORE_TEMPLATE_MARKERS,
    ):
        return make_plan_step(
            "template.dockerignore",
            description,
            "update",
            True,
            plan_msg("dockerignore template stale"),
        )
    return make_plan_step(
        "template.dockerignore",
        description,
        "noop",
        True,
        plan_msg("dockerignore template up to date"),
    )


def evaluate_template_odoo_conf(ctx: PrepareContext) -> PlanStep:
    description = plan_msg("Regenerate project odoo.conf from .odpm template")
    expected_host = ctx.host_ctx.user_env.postgres_service_name
    cluster = ctx.host_ctx.policy.is_cluster()
    skip_db_host_check = cluster or ci_manifest_db_override(
        ctx.manifest_view,
        is_ci=ctx.host_ctx.policy.is_ci(),
    )
    expected_for_regen = None if skip_db_host_check else expected_host
    template_stale = project_template_needs_upgrade(
        ctx.host_ctx.project_dir,
        constants.PROJECT_ODOO_TEMPLATE_CONFIG_FILE_RELATIVE_PATH,
        constants.ODOO_CONFIG_TEMPLATE_MARKERS,
    )
    path_odoo_conf = ctx.host_ctx.docker_layout.path_odoo_conf
    conf_stale = odoo_conf_on_disk_needs_regeneration(
        path_odoo_conf,
        expected_db_host=expected_for_regen,
        expect_empty_db_options=cluster,
    )
    if template_stale or conf_stale:
        if template_stale:
            reason = plan_msg("odoo config template stale")
        elif cluster:
            reason = plan_msg("odoo.conf db settings must be empty in cluster scenario")
        elif (
            not skip_db_host_check
            and odoo_conf_db_host_mismatch(path_odoo_conf, expected_host)
        ):
            reason = plan_msg(
                "odoo.conf db_host out of sync with postgres service ({EXPECTED})",
                EXPECTED=expected_host,
            )
        else:
            reason = plan_msg("odoo.conf missing db settings")
        return make_plan_step(
            "template.odoo_conf",
            description,
            "update",
            True,
            reason,
        )
    return make_plan_step(
        "template.odoo_conf",
        description,
        "noop",
        True,
        plan_msg("odoo.conf and template up to date"),
    )


def exec_template_dockerfile(ctx: PrepareContext) -> None:
    ctx.templates.generate_dockerfile()


def exec_template_dockerignore(ctx: PrepareContext) -> None:
    ctx.templates.generate_dockerignore()


def exec_template_odoo_conf(ctx: PrepareContext) -> None:
    ctx.templates.generate_config_file()
