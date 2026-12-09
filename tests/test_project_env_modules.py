import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from dev_project import constants
from dev_project.translations import _
from dev_project.host.cli.args import OdpmCliArgs
from dev_project.errors import PipelineError
from dev_project.project_env import CreateProjectEnvironment
from dev_project.host.ports import BootstrapHandle
from dev_project.project_env.base_image import BaseImageBuilder
from dev_project.project_env.services import (
    BaseImageService,
    CiImageBuildService,
    VscodeConfigurator,
)
from dev_project.project_dir_manager import ProjectDirManager
from dev_project.project_env.base_image_identity import (
    expected_base_image_identity,
    write_base_image_identity,
)
from dev_project.project_env.templates import (
    dockerfile_on_disk_needs_regeneration,
)
from dev_project.prepare.steps_template import evaluate_template_dockerfile
from dev_project.scenario_policy import ScenarioPolicy

class ProjectTemplatesTests(unittest.TestCase):
    def test_create_project_environment_does_not_set_config_project_env(self):
        class ConfigStub:
            user_env = MagicMock()

        config = ConfigStub()
        CreateProjectEnvironment(BootstrapHandle(_assembled=config))  # type: ignore[arg-type]
        self.assertFalse(hasattr(config, "project_env"))

    def _program_dir(self) -> str:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _make_manager(self, project_dir: str) -> ProjectDirManager:
        os.makedirs(
            os.path.join(project_dir, constants.PROJECT_SERVICE_DIRECTORY),
            exist_ok=True,
        )
        return ProjectDirManager(
            project_dir,
            OdpmCliArgs(),
            self._program_dir(),
        )

    def _make_env(self, project_dir: str) -> CreateProjectEnvironment:
        config = MagicMock()
        config.project_dir = project_dir
        config.docker_layout.project_dockerignore_template_path = os.path.join(
            project_dir,
            constants.PROJECT_DOCKERIGNORE_TEMPLATE_FILE_RELATIVE_PATH,
        )
        env = CreateProjectEnvironment(BootstrapHandle(_assembled=config))
        env._host_ctx = MagicMock()
        env._host_ctx.project_dir = project_dir
        env._host_ctx.docker_layout = config.docker_layout
        env._host_ctx.project_settings = config.project_settings
        env._host_ctx.policy = config.policy
        env._host_ctx.user_env = config.user_env
        return env

    def test_generate_dockerignore_writes_managed_file(self):
        with tempfile.TemporaryDirectory() as project_dir:
            manager = self._make_manager(project_dir)
            manager.rebuild_dockerignore_template()
            env = self._make_env(project_dir)
            env._templates.generate_dockerignore()

            dockerignore = Path(project_dir) / constants.DOCKERIGNORE
            self.assertTrue(dockerignore.is_file())
            content = dockerignore.read_text(encoding="utf-8")
            self.assertIn(
                _('Do not change this file, its content is generating automatically'),
                content,
            )
            self.assertIn("**/.git", content)

    def test_get_vscode_dir_path_creates_directory(self):
        with tempfile.TemporaryDirectory() as project_dir:
            env = self._make_env(project_dir)
            vscode_dir = VscodeConfigurator(env).get_vscode_dir_path()
            self.assertTrue(os.path.isdir(vscode_dir))
            self.assertEqual(vscode_dir, os.path.join(project_dir, ".vscode"))

    def test_generate_dockerfile_uses_policy_runtime_identity(self):
        with tempfile.TemporaryDirectory() as project_dir:
            manager = self._make_manager(project_dir)
            manager.rebuild_dockerfile_template(
                docker_template_filename="debian_13_dockerfile"
            )
            template_path = os.path.join(
                project_dir, ".odpm", "debian_13_dockerfile"
            )
            policy = ScenarioPolicy.from_scenario(constants.DEVELOPER_SCENARIO)
            config = MagicMock()
            config.project_dir = project_dir
            config.docker_layout.project_dockerfile_template_path = template_path
            config.policy = policy
            config.project_settings.arch = "amd64"
            config.project_settings.python_version = "3.12"
            config.project_settings.distro_name = "debian"
            config.project_settings.distro_version = "13"
            config.project_settings.distro_version_codename = constants.DISTRO_INFO["debian"]["13"]
            env = CreateProjectEnvironment(BootstrapHandle(_assembled=config))
            env._host_ctx = MagicMock()
            env._host_ctx.project_dir = project_dir
            env._host_ctx.docker_layout = config.docker_layout
            env._host_ctx.project_settings = config.project_settings
            env._host_ctx.policy = policy
            env._host_ctx.user_env = config.user_env
            env._templates.generate_dockerfile()

            dockerfile = Path(project_dir, constants.DOCKERFILE).read_text(
                encoding="utf-8"
            )
            self.assertIn(f"ARG USER_UID={policy.runtime_unix_uid()}", dockerfile)
            self.assertIn(f"ARG USER_GID={policy.runtime_unix_gid()}", dockerfile)
            self.assertIn(f"ARG USER_NAME={policy.runtime_unix_user()}", dockerfile)

    def test_generate_dockerfile_ci_uses_container_identity(self):
        with tempfile.TemporaryDirectory() as project_dir:
            manager = self._make_manager(project_dir)
            manager.rebuild_dockerfile_template(
                docker_template_filename="debian_13_dockerfile"
            )
            template_path = os.path.join(
                project_dir, ".odpm", "debian_13_dockerfile"
            )
            policy = ScenarioPolicy.from_scenario(constants.CI_SCENARIO)
            config = MagicMock()
            config.project_dir = project_dir
            config.docker_layout.project_dockerfile_template_path = template_path
            config.policy = policy
            config.project_settings.arch = "amd64"
            config.project_settings.python_version = "3.12"
            config.project_settings.distro_name = "debian"
            config.project_settings.distro_version = "13"
            config.project_settings.distro_version_codename = constants.DISTRO_INFO["debian"]["13"]
            env = CreateProjectEnvironment(BootstrapHandle(_assembled=config))
            env._host_ctx = MagicMock()
            env._host_ctx.project_dir = project_dir
            env._host_ctx.docker_layout = config.docker_layout
            env._host_ctx.project_settings = config.project_settings
            env._host_ctx.policy = policy
            env._host_ctx.user_env = config.user_env
            env._templates.generate_dockerfile()

            dockerfile = Path(project_dir, constants.DOCKERFILE).read_text(
                encoding="utf-8"
            )
            self.assertIn(f"ARG USER_UID={constants.CONTAINER_USER_UID}", dockerfile)
            self.assertIn(f"ARG USER_NAME={constants.CONTAINER_USER}", dockerfile)

    def _host_for_dockerfile(
        self, project_dir: str, template_path: str, policy: ScenarioPolicy
    ) -> MagicMock:
        host = MagicMock()
        host.project_dir = project_dir
        host.docker_layout.project_dockerfile_template_path = template_path
        host.policy = policy
        host.project_settings.arch = "amd64"
        host.project_settings.python_version = "3.12"
        host.project_settings.distro_name = "debian"
        host.project_settings.distro_version = "13"
        host.project_settings.distro_version_codename = constants.DISTRO_INFO[
            "debian"
        ]["13"]
        return host

    def test_dockerfile_needs_regen_when_odpm_template_content_changes(self):
        with tempfile.TemporaryDirectory() as project_dir:
            manager = self._make_manager(project_dir)
            manager.rebuild_dockerfile_template(
                docker_template_filename="debian_13_dockerfile_full"
            )
            template_path = os.path.join(
                project_dir, ".odpm", "debian_13_dockerfile_full"
            )
            policy = ScenarioPolicy.from_scenario(constants.CI_SCENARIO)
            host = self._host_for_dockerfile(project_dir, template_path, policy)
            config = MagicMock()
            config.project_dir = project_dir
            config.docker_layout.project_dockerfile_template_path = template_path
            config.policy = policy
            config.project_settings = host.project_settings
            env = CreateProjectEnvironment(BootstrapHandle(_assembled=config))
            env._host_ctx = host
            env._templates.generate_dockerfile()
            self.assertFalse(dockerfile_on_disk_needs_regeneration(host))

            Path(template_path).write_text(
                Path(template_path).read_text(encoding="utf-8")
                + "\n# odpm-template-bump\n",
                encoding="utf-8",
            )
            self.assertTrue(dockerfile_on_disk_needs_regeneration(host))

    def test_evaluate_template_dockerfile_updates_when_root_out_of_sync(self):
        """Stale root Dockerfile + matching identity + live markers → update."""
        with tempfile.TemporaryDirectory() as project_dir:
            manager = self._make_manager(project_dir)
            manager.rebuild_dockerfile_template(
                docker_template_filename="debian_13_dockerfile_full"
            )
            template_path = os.path.join(
                project_dir, ".odpm", "debian_13_dockerfile_full"
            )
            policy = ScenarioPolicy.from_scenario(constants.CI_SCENARIO)
            host = self._host_for_dockerfile(project_dir, template_path, policy)
            config = MagicMock()
            config.project_dir = project_dir
            config.docker_layout.project_dockerfile_template_path = template_path
            config.docker_layout.dockerfile_template_name = (
                "debian_13_dockerfile_full"
            )
            config.policy = policy
            config.project_settings = host.project_settings
            env = CreateProjectEnvironment(BootstrapHandle(_assembled=config))
            env._host_ctx = host
            env._templates.generate_dockerfile()
            write_base_image_identity(
                project_dir, expected_base_image_identity(host)
            )

            Path(template_path).write_text(
                Path(template_path).read_text(encoding="utf-8")
                + "\n# force-conf-style bump\n",
                encoding="utf-8",
            )
            # Markers still present; identity still matches old root Dockerfile.
            self.assertIn(
                "{PYTHON_VERSION}",
                Path(template_path).read_text(encoding="utf-8"),
            )

            ctx = MagicMock()
            ctx.host_ctx = host
            step = evaluate_template_dockerfile(ctx)
            self.assertEqual(step.outcome, "update")
            self.assertTrue(step.reason)


class BaseImageBuilderTests(unittest.TestCase):
    def _builder(self, **dotenv) -> BaseImageBuilder:

        config = MagicMock()
        config.project_dir = "/tmp/project"
        config.dockerfile_path = "/tmp/project/Dockerfile"
        config.docker_layout.odoo_image_name = "odoo-amd64-python-3.12-debian-120-ci"
        config.project_settings.arch = "amd64"
        config.project_settings.python_version = "3.12"
        config.project_settings.distro_name = "debian"
        config.project_settings.distro_version = "12.0"
        config.arguments = OdpmCliArgs()
        config.policy = ScenarioPolicy.from_scenario(constants.CI_SCENARIO)
        config.user_env = MagicMock()
        config.user_env.project_dotenv_dict.return_value = dict(dotenv)
        env = MagicMock()
        env.bootstrap = MagicMock(_assembled=config)
        host_ctx = MagicMock()
        host_ctx.project_dir = config.project_dir
        host_ctx.project_settings = config.project_settings
        host_ctx.arguments = config.arguments
        host_ctx.policy = config.policy
        host_ctx.user_env = config.user_env
        env.host_ctx = host_ctx
        return BaseImageBuilder(env)

    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    def test_base_image_exists_when_image_present(self, mock_exists):
        builder = self._builder()
        self.assertTrue(builder.base_image_exists())
        mock_exists.assert_called_once()
        self.assertEqual(mock_exists.call_args.kwargs.get("remote"), False)

    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=False,
    )
    def test_base_image_exists_returns_false_when_missing(self, _mock_exists):
        self.assertFalse(self._builder().base_image_exists())

    @patch("dev_project.project_env.base_image.get_ci_image_build_backend")
    def test_build_base_image_raises_pipeline_error_on_failure(self, mock_factory):
        backend = MagicMock()
        backend.build.side_effect = PipelineError("fail", exit_code=1)
        mock_factory.return_value = backend
        with self.assertRaises(PipelineError) as ctx:
            self._builder().build_base_image()
        self.assertEqual(ctx.exception.exit_code, 1)

    @patch("dev_project.project_env.base_image.get_ci_image_build_backend")
    def test_build_base_image_uses_backend_docker(self, mock_factory):
        backend = MagicMock()
        mock_factory.return_value = backend
        builder = self._builder()
        builder.build_base_image()
        mock_factory.assert_called_once_with("docker")
        spec = backend.build.call_args.args[0]
        self.assertEqual(spec.tag, builder.resolve_base_image_ref())
        self.assertFalse(spec.push)
        self.assertEqual(spec.context_dir, "/tmp/project")
        self.assertEqual(spec.dockerfile, "/tmp/project/Dockerfile")

    @patch("dev_project.project_env.base_image.get_ci_image_build_backend")
    def test_build_base_image_empty_dockerfile_defaults_to_file(self, mock_factory):
        backend = MagicMock()
        mock_factory.return_value = backend
        builder = self._builder()
        builder.env.bootstrap.dockerfile_path = ""
        builder.build_base_image()
        spec = backend.build.call_args.args[0]
        self.assertEqual(spec.dockerfile, "/tmp/project/Dockerfile")
        self.assertFalse(spec.dockerfile.endswith("/"))
        self.assertNotEqual(os.path.basename(spec.dockerfile), ".")

    def test_kaniko_requires_registry(self):
        builder = self._builder(
            **{constants.ODPM_CI_IMAGE_BUILDER_ENV: "kaniko"}
        )
        with self.assertRaises(PipelineError) as ctx:
            builder.resolve_base_image_ref()
        self.assertIn(constants.ODPM_BASE_IMAGE_REGISTRY_ENV, str(ctx.exception))

    @patch("dev_project.project_env.base_image.get_ci_image_build_backend")
    def test_kaniko_base_always_pushes(self, mock_factory):
        backend = MagicMock()
        mock_factory.return_value = backend
        builder = self._builder(
            **{
                constants.ODPM_CI_IMAGE_BUILDER_ENV: "kaniko",
                constants.ODPM_BASE_IMAGE_REGISTRY_ENV: "registry.example.com/odpm",
            }
        )
        builder.build_base_image()
        mock_factory.assert_called_once_with("kaniko")
        spec = backend.build.call_args.args[0]
        self.assertTrue(spec.push)
        self.assertTrue(spec.tag.startswith("registry.example.com/odpm/"))
        self.assertTrue(spec.tag.endswith(":latest"))

    @patch("dev_project.project_env.base_image.resolve_image_digest", return_value="sha256:new")
    @patch("dev_project.project_env.base_image.write_base_image_identity")
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=False,
    )
    def test_ensure_base_image_builds_when_missing(
        self, _mock_exists, mock_build, mock_write_identity, _mock_digest
    ):
        self._builder().ensure_base_image()
        mock_build.assert_called_once()
        mock_write_identity.assert_called_once()
        self.assertEqual(
            mock_write_identity.call_args.args[1].get("digest"), "sha256:new"
        )

    @patch("dev_project.project_env.base_image.resolve_image_digest", return_value="sha256:x")
    @patch("dev_project.project_env.base_image.write_base_image_identity")
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.read_base_image_identity",
        return_value=None,
    )
    def test_ensure_base_image_miss_when_stamp_missing(
        self,
        _mock_read,
        _mock_exists,
        mock_build,
        _mock_write_identity,
        _mock_digest,
    ):
        with self.assertLogs("dev_project.project_env.base_image", level="INFO") as logs:
            self._builder().ensure_base_image()
        self.assertTrue(
            any("missing_identity_stamp" in message for message in logs.output)
        )
        mock_build.assert_called_once()

    @patch("dev_project.project_env.base_image.resolve_image_digest", return_value="sha256:x")
    @patch("dev_project.project_env.base_image.write_base_image_identity")
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.base_image_identity_matches",
        return_value=False,
    )
    @patch(
        "dev_project.project_env.base_image.expected_base_image_identity",
        return_value={
            "user": "odoo",
            "uid": "1000",
            "gid": "1000",
            "base_image_profile": "full",
            "dockerfile_sha256": "abc",
        },
    )
    @patch(
        "dev_project.project_env.base_image.read_base_image_identity",
        return_value={
            "user": "odoo",
            "uid": "9999",
            "gid": "9999",
            "base_image_profile": "full",
            "dockerfile_sha256": "abc",
        },
    )
    def test_ensure_base_image_logs_identity_mismatch(
        self,
        _mock_read,
        _mock_expected,
        _mock_matches,
        _mock_exists,
        mock_build,
        _mock_write_identity,
        _mock_digest,
    ):
        with self.assertLogs("dev_project.project_env.base_image", level="INFO") as logs:
            self._builder().ensure_base_image()
        self.assertTrue(
            any("runtime Unix identity changed" in message for message in logs.output)
        )
        mock_build.assert_called_once()

    @patch("dev_project.project_env.base_image.resolve_image_digest", return_value="sha256:new")
    @patch("dev_project.project_env.base_image.write_base_image_identity")
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.base_image_identity_matches",
        return_value=False,
    )
    @patch(
        "dev_project.project_env.base_image.read_base_image_identity",
        return_value={
            "user": "odoo",
            "uid": "9999",
            "gid": "9999",
            "base_image_profile": "full",
            "dockerfile_sha256": "abc",
        },
    )
    def test_ensure_base_image_rebuilds_when_identity_mismatch(
        self,
        _mock_read,
        _mock_matches,
        _mock_exists,
        mock_build,
        mock_write_identity,
        _mock_digest,
    ):
        self._builder().ensure_base_image()
        mock_build.assert_called_once()
        mock_write_identity.assert_called_once()

    @patch(
        "dev_project.project_env.base_image.resolve_image_digest",
        return_value="sha256:same",
    )
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.base_image_identity_matches",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.read_base_image_identity",
        return_value={
            "user": "odoo",
            "uid": "1000",
            "gid": "1000",
            "base_image_profile": "ci",
            "dockerfile_sha256": "abc",
            "digest": "sha256:same",
        },
    )
    def test_ensure_base_image_skips_when_image_and_identity_match(
        self, _mock_read, _mock_matches, _mock_exists, mock_build, _mock_digest
    ):
        self._builder().ensure_base_image()
        mock_build.assert_not_called()

    @patch(
        "dev_project.project_env.base_image.resolve_image_digest",
        return_value="sha256:new",
    )
    @patch("dev_project.project_env.base_image.write_base_image_identity")
    @patch.object(BaseImageBuilder, "build_base_image")
    @patch(
        "dev_project.project_env.base_image.image_ref_exists",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.base_image_identity_matches",
        return_value=True,
    )
    @patch(
        "dev_project.project_env.base_image.read_base_image_identity",
        return_value={
            "user": "odoo",
            "uid": "1000",
            "gid": "1000",
            "base_image_profile": "ci",
            "dockerfile_sha256": "abc",
            "digest": "sha256:old",
        },
    )
    def test_ensure_base_image_miss_on_digest_drift(
        self,
        _mock_read,
        _mock_matches,
        _mock_exists,
        mock_build,
        _mock_write,
        _mock_digest,
    ):
        with self.assertLogs("dev_project.project_env.base_image", level="INFO") as logs:
            self._builder().ensure_base_image()
        self.assertTrue(
            any("base_digest_drift" in message for message in logs.output)
        )
        mock_build.assert_called_once()


class BaseImageServiceTests(unittest.TestCase):
    @patch.object(BaseImageBuilder, "ensure_base_image")
    def test_ensure_base_image_delegates_to_builder(self, mock_ensure):
        config = MagicMock()
        env = MagicMock()
        env.bootstrap = MagicMock(_assembled=config)
        BaseImageService(env).ensure_base_image()
        mock_ensure.assert_called_once()


class CiImageBuildServiceTests(unittest.TestCase):
    def _service(self) -> CiImageBuildService:

        config = MagicMock()
        config.project_dir = "/tmp/project"
        config.docker_layout.odoo_ci_image_name = "odoo-ci:test"
        config.docker_layout.odoo_image_name = "odoo-base:test"
        config.project_settings.arch = "amd64"
        config.docker_layout.ci_build_context_dir = "/tmp/project/.odpm/ci-build-context"
        config.arguments = OdpmCliArgs()
        env = MagicMock()
        env.bootstrap = MagicMock(_assembled=config)
        env.host_ctx = MagicMock()
        env.host_ctx.arguments = config.arguments
        env.mapped_folders = []
        return CiImageBuildService(env)

    @patch(
        "dev_project.image_layers.run_layered_build",
        side_effect=PipelineError("layered build failed", exit_code=2),
    )
    def test_build_ci_image_raises_pipeline_error_on_failure(
        self,
        mock_layered,
    ):
        service = self._service()
        with self.assertRaises(PipelineError) as ctx:
            service.build_ci_image()
        self.assertEqual(ctx.exception.exit_code, 2)
        mock_layered.assert_called_once_with(service.env, service.env.host_ctx.arguments)


if __name__ == "__main__":
    unittest.main()
