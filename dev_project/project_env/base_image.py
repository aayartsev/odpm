from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .. import constants
from ..image_layers.registry import image_ref_exists, resolve_image_digest
from ..translations import _
from ..errors import PipelineError
from ..logging import get_module_logger
from ..system_check_policy import environ_from_host_context
from .base_image_identity import (
    base_image_identity_matches,
    expected_base_image_identity,
    read_base_image_identity,
    write_base_image_identity,
)
from .image_build import (
    ImageBuildSpec,
    get_ci_image_build_backend,
    resolve_ci_image_builder,
)
from .image_build.resolve import resolve_base_image_registry

if TYPE_CHECKING:
    from .environment import CreateProjectEnvironment

_logger = get_module_logger(__name__)


def _identity_mismatch_reason(host_ctx, *, image_ref: str | None = None) -> str | None:
    stamp = read_base_image_identity(host_ctx.project_dir)
    expected = expected_base_image_identity(host_ctx, image_ref=image_ref)
    if stamp is None:
        return "missing_identity_stamp"
    if stamp.get("base_image_profile") != expected.get("base_image_profile"):
        return (
            f"base image profile changed "
            f"({stamp.get('base_image_profile')!r} -> {expected.get('base_image_profile')!r})"
        )
    if stamp.get("dockerfile_sha256") != expected.get("dockerfile_sha256"):
        return "dockerfile_sha256"
    if (
        stamp.get("user") != expected.get("user")
        or stamp.get("uid") != expected.get("uid")
        or stamp.get("gid") != expected.get("gid")
    ):
        return "runtime Unix identity changed"
    if image_ref and stamp.get("image_ref") not in (None, image_ref):
        return (
            f"base image registry ref changed "
            f"({stamp.get('image_ref')!r} -> {image_ref!r})"
        )
    return None


class BaseImageBuilder:
    def __init__(self, env: CreateProjectEnvironment) -> None:
        self.env = env

    def _builder_environ(self) -> dict[str, str]:
        return environ_from_host_context(self.env.host_ctx)

    def _builder_name(self) -> str:
        return resolve_ci_image_builder(
            self.env.host_ctx.arguments, environ=self._builder_environ()
        )

    def _use_remote_presence(self) -> bool:
        """Kaniko base is always registry-backed; docker builder is local."""
        return self._builder_name() == constants.CI_IMAGE_BUILDER_KANIKO

    def resolve_base_image_ref(self) -> str:
        environ = self._builder_environ()
        builder_name = self._builder_name()
        registry = resolve_base_image_registry(environ)
        if builder_name == constants.CI_IMAGE_BUILDER_KANIKO:
            if not registry:
                message = _(
                    "Kaniko base image build requires {ENV} "
                    "(registry prefix for a pullable base image)."
                ).format(ENV=constants.ODPM_BASE_IMAGE_REGISTRY_ENV)
                raise PipelineError(message)
            return self.env.bootstrap.resolve_base_image_ref(registry=registry)
        return self.env.bootstrap.resolve_base_image_ref(registry=None)

    def base_image_exists(self) -> bool:
        image_ref = self.resolve_base_image_ref()
        remote = self._use_remote_presence()
        return image_ref_exists(image_ref, remote=remote, force=False)

    def resolve_base_digest(self) -> str | None:
        image_ref = self.resolve_base_image_ref()
        return resolve_image_digest(
            image_ref, remote=self._use_remote_presence()
        )

    def build_base_image(self) -> None:
        host_ctx = self.env.host_ctx
        environ = self._builder_environ()
        builder_name = resolve_ci_image_builder(
            host_ctx.arguments, environ=environ
        )
        image_ref = self.resolve_base_image_ref()
        push = builder_name == constants.CI_IMAGE_BUILDER_KANIKO
        dockerfile = (self.env.bootstrap.dockerfile_path or "").strip()
        if (
            not dockerfile
            or dockerfile in (".", "..")
            or dockerfile.endswith(("/", os.sep))
            or (os.path.isdir(dockerfile) and not os.path.isfile(dockerfile))
        ):
            dockerfile = os.path.join(host_ctx.project_dir, constants.DOCKERFILE)
        self.env.bootstrap.dockerfile_path = dockerfile
        spec = ImageBuildSpec(
            context_dir=host_ctx.project_dir,
            dockerfile=dockerfile,
            tag=image_ref,
            platform=f"linux/{host_ctx.project_settings.arch}",
            push=push,
            project_dir=host_ctx.project_dir,
        )
        get_ci_image_build_backend(builder_name).build(spec)

    def _write_identity(self, *, image_ref: str, digest: str | None) -> None:
        identity = expected_base_image_identity(
            self.env.host_ctx, image_ref=image_ref
        )
        if digest:
            identity["digest"] = digest
        write_base_image_identity(self.env.host_ctx.project_dir, identity)

    def ensure_base_image(self) -> None:
        host_ctx = self.env.host_ctx
        image_ref = self.resolve_base_image_ref()
        remote = self._use_remote_presence()
        present = image_ref_exists(image_ref, remote=remote, force=False)
        stamp = read_base_image_identity(host_ctx.project_dir)
        identity_ok = base_image_identity_matches(
            host_ctx, image_ref=image_ref
        )

        if not present:
            reason = "not_present"
            _logger.info(
                "image base ensure: miss — %s [reason=%s]",
                image_ref,
                reason,
            )
            self.build_base_image()
            digest = resolve_image_digest(image_ref, remote=remote)
            self._write_identity(image_ref=image_ref, digest=digest)
            _logger.info("image base ensure: done %s", image_ref)
            return

        if stamp is None:
            reason = "missing_identity_stamp"
            _logger.info(
                "image base ensure: miss — %s [reason=%s]",
                image_ref,
                reason,
            )
            self.build_base_image()
            digest = resolve_image_digest(image_ref, remote=remote)
            self._write_identity(image_ref=image_ref, digest=digest)
            _logger.info("image base ensure: done %s", image_ref)
            return

        if not identity_ok:
            reason = _identity_mismatch_reason(host_ctx, image_ref=image_ref) or (
                "identity_mismatch"
            )
            _logger.info(
                "image base ensure: miss — %s [reason=%s]",
                image_ref,
                reason,
            )
            self.build_base_image()
            digest = resolve_image_digest(image_ref, remote=remote)
            self._write_identity(image_ref=image_ref, digest=digest)
            _logger.info("image base ensure: done %s", image_ref)
            return

        current_digest = resolve_image_digest(image_ref, remote=remote)
        stamped_digest = stamp.get("digest")
        if (
            isinstance(stamped_digest, str)
            and stamped_digest
            and current_digest
            and stamped_digest != current_digest
        ):
            _logger.info(
                "image base ensure: miss — %s [reason=base_digest_drift]",
                image_ref,
            )
            self.build_base_image()
            digest = resolve_image_digest(image_ref, remote=remote)
            self._write_identity(image_ref=image_ref, digest=digest)
            _logger.info("image base ensure: done %s", image_ref)
            return

        _logger.info("image base ensure: skip — %s", image_ref)
        if not stamped_digest and current_digest:
            self._write_identity(image_ref=image_ref, digest=current_digest)
