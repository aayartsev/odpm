"""Scenario-specific policy for compose and odpm pipeline."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from . import constants
from .debugger import (
    DEFAULT_DEBUGGER_BACKEND,
    get_backend,
    normalize_debugger_requirements,
)
from .debugger.constants import (
    DEBUGGER_BACKEND_PYDEVD_CONNECT,
    DEFAULT_DEBUGGER_CONNECT_HOST,
)
from .dockerfile_profiles import (
    BaseImageProfile,
    resolve_base_image_profile,
)
from .ide_stubs import normalize_odoo_stubs_requirements
from .policy_compose import (
    effective_binds,
    password_bootstrap_enabled,
    resolve_security_profile,
)
from .security_profiles import SecurityProfile

VenvMode = Literal["fresh", "baked"]

_LOCALHOST_BIND = "127.0.0.1"


def format_published_port(port_spec: str | dict) -> str | dict:
    """Bind a Compose port publish to 127.0.0.1 when no host IP is set."""
    if isinstance(port_spec, dict):
        if port_spec.get("host_ip"):
            return port_spec
        return {**port_spec, "host_ip": _LOCALHOST_BIND}
    if not isinstance(port_spec, str):
        return port_spec
    value = port_spec.strip()
    if not value:
        return value
    if value.startswith("["):
        return value
    parts = value.split(":")
    if len(parts) >= 3 and ("." in parts[0] or parts[0] == "localhost"):
        return value
    return f"{_LOCALHOST_BIND}:{value}"


@dataclass(frozen=True)
class ScenarioPolicy:
    scenario: str
    odoo_image_attr: str
    include_odoo_volumes: bool
    include_debugger_port: bool
    bind_postgres_localhost: bool
    bind_published_ports_localhost: bool
    include_debugpy: bool
    install_debugpy: bool
    install_odoo_stubs: bool
    apply_dev_mode: bool
    skip_ide_config: bool
    allow_build_image: bool
    venv_mode: VenvMode
    uses_host_identity: bool
    base_image_profile: BaseImageProfile
    security_profile: SecurityProfile

    def __post_init__(self) -> None:
        if self.include_debugpy and not self.install_debugpy:
            raise ValueError(
                f"Scenario {self.scenario!r}: include_debugpy requires install_debugpy"
            )

    @classmethod
    def from_scenario(
        cls,
        scenario: str,
        *,
        base_image_profile: BaseImageProfile | None = None,
        security_profile: SecurityProfile | None = None,
    ) -> ScenarioPolicy:
        normalized = scenario or constants.DEFAULT_ODPM_SCENARIO
        if normalized not in constants.ODPM_SCENARIO_VALUES:
            normalized = constants.DEFAULT_ODPM_SCENARIO

        effective_security = resolve_security_profile(
            normalized, override=security_profile
        )
        pg_bind, pub_bind = effective_binds(normalized, effective_security)

        if normalized in constants.IMAGE_SCENARIOS:
            policy = cls(
                scenario=normalized,
                odoo_image_attr="odoo_ci_image_name",
                include_odoo_volumes=False,
                include_debugger_port=False,
                bind_postgres_localhost=pg_bind,
                bind_published_ports_localhost=pub_bind,
                include_debugpy=False,
                install_debugpy=False,
                install_odoo_stubs=False,
                apply_dev_mode=False,
                skip_ide_config=True,
                allow_build_image=True,
                venv_mode=constants.VENV_MODE_BAKED,
                uses_host_identity=False,
                base_image_profile="ci",
                security_profile=effective_security,
            )
        elif normalized == constants.SERVER_SCENARIO:
            policy = cls(
                scenario=normalized,
                odoo_image_attr="odoo_image_name",
                include_odoo_volumes=True,
                include_debugger_port=False,
                bind_postgres_localhost=pg_bind,
                bind_published_ports_localhost=pub_bind,
                include_debugpy=False,
                install_debugpy=False,
                install_odoo_stubs=False,
                apply_dev_mode=False,
                skip_ide_config=False,
                allow_build_image=False,
                venv_mode=constants.VENV_MODE_FRESH,
                uses_host_identity=True,
                base_image_profile="medium",
                security_profile=effective_security,
            )
        else:
            policy = cls(
                scenario=constants.DEVELOPER_SCENARIO,
                odoo_image_attr="odoo_image_name",
                include_odoo_volumes=True,
                include_debugger_port=True,
                bind_postgres_localhost=pg_bind,
                bind_published_ports_localhost=pub_bind,
                include_debugpy=True,
                install_debugpy=True,
                install_odoo_stubs=True,
                apply_dev_mode=True,
                skip_ide_config=False,
                allow_build_image=False,
                venv_mode=constants.VENV_MODE_FRESH,
                uses_host_identity=True,
                base_image_profile="full",
                security_profile=effective_security,
            )
        effective = resolve_base_image_profile(
            policy.scenario, override=base_image_profile
        )
        if effective == policy.base_image_profile:
            return policy
        return replace(policy, base_image_profile=effective)

    def is_hardened(self) -> bool:
        return self.security_profile == "hardened"

    def should_bootstrap_odoo_password_secrets(self) -> bool:
        """True when hardened file-provider bootstrap of Odoo password secrets applies."""
        return password_bootstrap_enabled(self.scenario, self.security_profile)

    @property
    def skip_vscode(self) -> bool:
        """Deprecated alias for :attr:`skip_ide_config` (VS Code + PyCharm configurators)."""
        return self.skip_ide_config

    def venv_is_baked(self) -> bool:
        return self.venv_mode == constants.VENV_MODE_BAKED

    def allows_venv_recreate(self) -> bool:
        """Fresh mode may rebuild venv; baked mode only validates pre-installed venv."""
        return self.venv_mode == constants.VENV_MODE_FRESH

    def is_ci(self) -> bool:
        return self.scenario == constants.CI_SCENARIO

    def is_cluster(self) -> bool:
        return self.scenario == constants.CLUSTER_SCENARIO

    def builds_image(self) -> bool:
        """CI and cluster bake a self-contained image; config is not mounted from host."""
        return self.scenario in constants.IMAGE_SCENARIOS

    def is_developer(self) -> bool:
        return self.scenario == constants.DEVELOPER_SCENARIO

    def is_server(self) -> bool:
        return self.scenario == constants.SERVER_SCENARIO

    def compose_service_restart_policy(self) -> str | None:
        """Docker restart policy for built-in db/odoo services (server: survive host reboot)."""
        if self.is_server():
            return "unless-stopped"
        return None

    def report_compose_failure_on_host(self) -> bool:
        """Whether to emit a host summary when ``docker compose up`` exits non-zero."""
        return not self.is_developer()

    def mount_runtime_config_from_host(self) -> bool:
        """Dev/server mount .odpm/runtime/config.json; CI/cluster bake config into the image."""
        return not self.builds_image()

    def mount_runtime_secrets_from_host(self) -> bool:
        """Dev/server mount .odpm/runtime/secrets.json; CI/cluster have no host secrets file."""
        return not self.builds_image()

    def runtime_unix_user(self) -> str:
        """Unix user for compose and base image (host-aligned except CI)."""
        if self.uses_host_identity:
            return constants.HOST_USER
        return constants.CONTAINER_USER

    def runtime_unix_uid(self) -> str:
        if self.uses_host_identity:
            return str(constants.HOST_USER_UID)
        return constants.CONTAINER_USER_UID

    def runtime_unix_gid(self) -> str:
        if self.uses_host_identity:
            return str(constants.HOST_USER_GID)
        return constants.CONTAINER_USER_GID

    def runtime_unix_password(self) -> str:
        """Container login password for Dockerfile useradd (not the host password)."""
        return constants.CONTAINER_PASSWORD

    def debugpy_requirement(self, python_version: str) -> str | None:
        if not self.install_debugpy:
            return None
        return constants.DEBUGPY.get(python_version, constants.DEFAULT_DEBUGPY)

    def normalize_requirements(
        self,
        requirements_txt: list[str],
        *,
        python_version: str,
        odoo_version: str = "",
        debugger_backend: str | None = None,
    ) -> list[str]:
        backend_id = debugger_backend or DEFAULT_DEBUGGER_BACKEND
        after_debugger = normalize_debugger_requirements(
            requirements_txt,
            python_version=python_version,
            debugger_backend=backend_id,
            install_debugger=self.install_debugpy,
        )
        return normalize_odoo_stubs_requirements(
            after_debugger,
            odoo_version=odoo_version,
            install_odoo_stubs=self.install_odoo_stubs,
        )

    def should_publish_debugger_port(self, debugger_backend: str | None = None) -> bool:
        if not self.include_debugger_port:
            return False
        backend_id = debugger_backend or DEFAULT_DEBUGGER_BACKEND
        return get_backend(backend_id).needs_compose_port_publish

    def build_dev_extra_ports(
        self, debugger_port_map: str, *, debugger_backend: str | None = None
    ) -> str:
        if not self.should_publish_debugger_port(debugger_backend):
            return ""
        return f"      - {debugger_port_map}\n"

    def should_add_debugger_extra_hosts(
        self, debugger_backend: str | None = None
    ) -> bool:
        if not self.include_debugger_port:
            return False
        backend_id = debugger_backend or DEFAULT_DEBUGGER_BACKEND
        return backend_id == DEBUGGER_BACKEND_PYDEVD_CONNECT

    def build_dev_extra_hosts(
        self, connect_host: str, *, debugger_backend: str | None = None
    ) -> str:
        if not self.should_add_debugger_extra_hosts(debugger_backend):
            return ""
        if connect_host.strip() != DEFAULT_DEBUGGER_CONNECT_HOST:
            return ""
        return '    extra_hosts:\n      - "host.docker.internal:host-gateway"\n'

    def build_postgres_port_map(self, port_map: str) -> str:
        if self.bind_postgres_localhost:
            return format_published_port(port_map)
        return port_map

    def build_pythonwarnings_env_line(self, *, indent: int = 6) -> str:
        """Suppress docutils DeprecationWarning noise in developer logs only."""
        if not self.is_developer():
            return ""
        prefix = " " * indent
        return (
            f"{prefix}- {constants.PYTHONWARNINGS_ENV}="
            f"{constants.PYTHONWARNINGS_DEV_DOCUTILS}\n"
        )

    def build_odoo_volumes_block(self, mapped_volumes: str) -> str:
        if not mapped_volumes.strip():
            return ""
        return f"    volumes:{mapped_volumes}\n"
