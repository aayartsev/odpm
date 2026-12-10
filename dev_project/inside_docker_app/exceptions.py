"""Container-side error hierarchy (separate from host ``dev_project.errors``)."""

from ..constants import EXIT_CLUSTER_CONFIG_INVALID, EXIT_MODULES_FAILED


class ContainerError(Exception):
    def __init__(self, message: str, *, exit_code: int = 1) -> None:
        self.exit_code = exit_code
        super().__init__(message)


class VenvError(ContainerError):
    def __init__(
        self, message: str, *, exit_code: int = 1, output: str = ""
    ) -> None:
        self.output = output
        super().__init__(message, exit_code=exit_code)


class ConfigValidationError(ContainerError):
    pass


class PostgresError(ContainerError):
    pass


class OdooStartupError(ContainerError):
    pass


class TenantDatabaseError(PostgresError):
    """Tenant database is missing or partially initialized (cluster)."""


class ClusterConfigError(ContainerError):
    """Pod configuration is invalid; retrying will not help (cluster)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, exit_code=EXIT_CLUSTER_CONFIG_INVALID)


class ModulesError(ContainerError):
    """Installing or updating modules did not complete (cluster bootstrap_only)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, exit_code=EXIT_MODULES_FAILED)


class NonExistentParameter(ContainerError):
    """Legacy name kept for backward compatibility."""

    def __init__(self, message: str) -> None:
        super().__init__(message, exit_code=1)
