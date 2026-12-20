import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from dev_project.bake_venv import (
    PipRunner,
    VenvInstallSpec,
    _is_uv_extract_failure,
    _make_pip_runner,
    _uv_install_argv_to_pip,
    activate_venv,
    apply_venv_env,
    build_spec_from_config,
    create_venv,
    install_fresh,
    install_odoo_requirement_packages,
    main,
    materialize_odoo_requirements_path,
    patch_odoo_requirements_gevent_line,
    patch_odoo_requirements_libsass_line,
    resolve_gevent_requirement,
    resolve_libsass_requirement,
    resolve_use_uv,
    run_pip_command,
)
from dev_project import constants
from dev_project.container_config import ContainerConfig
from dev_project.inside_docker_app.exceptions import VenvError
from dev_project import bake_venv
from tests.container_config_helpers import minimal_container_config_dict


def _spec(**overrides) -> VenvInstallSpec:
    base = {
        "project_dir": "/tmp/project",
        "venv_dir": "/tmp/project/.venv",
        "odoo_requirements_path": "/tmp/project/odoo/requirements.txt",
        "extra_packages": [],
        "python_version": "3.12",
    }
    base.update(overrides)
    return VenvInstallSpec(**base)


class RunPipCommandTests(unittest.TestCase):
    @patch("dev_project.bake_venv.subprocess.run")
    def test_run_pip_command_uses_argv_without_shell(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)

        run_pip_command("python3 -m pip install wheel", cwd="/tmp/project")

        mock_run.assert_called_once()
        cmd, kwargs = mock_run.call_args
        self.assertEqual(
            cmd[0],
            ["python3", "-m", "pip", "install", "wheel"],
        )
        self.assertNotIn("shell", kwargs)
        self.assertEqual(kwargs["cwd"], "/tmp/project")

    @patch("dev_project.bake_venv.subprocess.run")
    def test_run_pip_command_failure_raises_venv_error(self, mock_run):
        mock_run.return_value = MagicMock(returncode=17)

        with self.assertRaises(VenvError) as ctx:
            run_pip_command("uv pip install requests --link-mode=copy", cwd="/tmp")

        self.assertEqual(ctx.exception.exit_code, 17)


class PipRunnerTests(unittest.TestCase):
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_odoo_requirement_packages_installs_implicit_packages(self, mock_run):
        pip = PipRunner(base_cmd=["uv"], pip_extra_args=["--link-mode=copy"], cwd="/home/odoo")

        install_odoo_requirement_packages(
            ["wheel"],
            pip,
            "/home/odoo/requirements.txt",
            python_version="3.12",
        )
        mock_run.assert_called()
        install_calls = [call.args[0] for call in mock_run.call_args_list]
        self.assertTrue(
            any("decorator" in cmd for cmd in install_calls),
            msg=f"expected implicit decorator install, got: {install_calls}",
        )

    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_builds_list_argv(self, mock_run):
        pip = PipRunner(base_cmd=["uv"], pip_extra_args=["--link-mode=copy"], cwd="/home/odoo")
        pip.install("setuptools", "wheel")
        mock_run.assert_called_once_with(
            ["uv", "pip", "install", "--link-mode=copy", "setuptools", "wheel"],
            cwd="/home/odoo",
        )

    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._clear_uv_download_cache")
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_retries_then_succeeds(self, mock_run, mock_clear, _mock_sleep):
        mock_run.side_effect = [
            VenvError("fail", exit_code=1),
            None,
        ]
        pip = PipRunner(base_cmd=["uv"], pip_extra_args=[], cwd="/home/odoo")
        pip.install("pypdf2==1.26.0")
        self.assertEqual(mock_run.call_count, 2)
        mock_clear.assert_called_once()

    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._clear_uv_download_cache")
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_retries_exhausted(self, mock_run, mock_clear, _mock_sleep):
        mock_run.side_effect = VenvError("fail", exit_code=7)
        pip = PipRunner(base_cmd=["uv"], pip_extra_args=[], cwd="/home/odoo")
        with self.assertRaises(VenvError) as ctx:
            pip.install("pypdf2==1.26.0")
        self.assertEqual(ctx.exception.exit_code, 7)
        self.assertEqual(mock_run.call_count, 3)
        self.assertEqual(mock_clear.call_count, 2)

    @patch("dev_project.bake_venv._ensure_venv_has_pip")
    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._clear_uv_download_cache")
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_extract_failure_falls_back_to_pip(
        self, mock_run, mock_clear, _mock_sleep, mock_ensure_pip
    ):
        mock_run.side_effect = [
            VenvError(
                "fail",
                exit_code=1,
                output="error: Failed to extract archive: Invalid tar",
            ),
            None,
        ]
        pip = PipRunner(
            base_cmd=["uv"],
            pip_extra_args=[
                "--link-mode=copy",
                "--find-links",
                "/tmp/wheels",
                "--python",
                "/home/odoo/.venv/bin/python3",
            ],
            cwd="/home/odoo",
        )
        pip.install("pypdf2==1.26.0")
        self.assertEqual(mock_run.call_count, 2)
        mock_clear.assert_not_called()
        mock_ensure_pip.assert_called_once_with("/home/odoo/.venv/bin/python3")
        pip_argv = mock_run.call_args_list[1].args[0]
        self.assertEqual(
            pip_argv,
            [
                "/home/odoo/.venv/bin/python3",
                "-m",
                "pip",
                "install",
                "--find-links",
                "/tmp/wheels",
                "pypdf2==1.26.0",
            ],
        )

    @patch("dev_project.bake_venv._ensure_venv_has_pip")
    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._clear_uv_download_cache")
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_requirements_extract_falls_back_to_pip(
        self, mock_run, mock_clear, _mock_sleep, mock_ensure_pip
    ):
        mock_run.side_effect = [
            VenvError(
                "fail",
                exit_code=2,
                output="Failed to extract: bad sdist",
            ),
            None,
        ]
        pip = PipRunner(
            base_cmd=["uv"],
            pip_extra_args=["--python", "/venv/bin/python3"],
            cwd="/home/odoo",
        )
        pip.install_requirements("/tmp/reqs.txt")
        self.assertEqual(mock_run.call_count, 2)
        mock_clear.assert_not_called()
        mock_ensure_pip.assert_called_once_with("/venv/bin/python3")
        self.assertEqual(
            mock_run.call_args_list[1].args[0],
            [
                "/venv/bin/python3",
                "-m",
                "pip",
                "install",
                "-r",
                "/tmp/reqs.txt",
            ],
        )

    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._clear_uv_download_cache")
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_non_extract_does_not_fallback_to_pip(
        self, mock_run, mock_clear, _mock_sleep
    ):
        mock_run.side_effect = VenvError(
            "fail", exit_code=7, output="network unreachable"
        )
        pip = PipRunner(
            base_cmd=["uv"],
            pip_extra_args=["--python", "/venv/bin/python3"],
            cwd="/home/odoo",
        )
        with self.assertRaises(VenvError):
            pip.install("requests")
        self.assertEqual(mock_run.call_count, 3)
        self.assertTrue(all(c.args[0][0] == "uv" for c in mock_run.call_args_list))
        self.assertEqual(mock_clear.call_count, 2)


class EnsureVenvHasPipTests(unittest.TestCase):
    @patch("dev_project.bake_venv.subprocess.run")
    def test_pip_present_does_nothing(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        bake_venv._ensure_venv_has_pip("/venv/bin/python3")
        mock_run.assert_called_once()
        self.assertEqual(
            mock_run.call_args.args[0], ["/venv/bin/python3", "-c", "import pip"]
        )

    @patch("dev_project.bake_venv.subprocess.run")
    def test_missing_pip_seeded_by_ensurepip(self, mock_run):
        mock_run.side_effect = [MagicMock(returncode=1), MagicMock(returncode=0)]
        bake_venv._ensure_venv_has_pip("/venv/bin/python3")
        self.assertEqual(
            mock_run.call_args_list[1].args[0],
            ["/venv/bin/python3", "-m", "ensurepip", "--upgrade"],
        )
        self.assertEqual(mock_run.call_count, 2)

    @patch("dev_project.bake_venv.subprocess.run")
    def test_ensurepip_failure_falls_back_to_uv_pip_install_pip(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=1),
            MagicMock(returncode=1),
            MagicMock(returncode=0),
        ]
        bake_venv._ensure_venv_has_pip("/venv/bin/python3")
        self.assertEqual(
            mock_run.call_args_list[2].args[0],
            ["uv", "pip", "install", "--python", "/venv/bin/python3", "pip"],
        )

    @patch("dev_project.bake_venv.subprocess.run")
    def test_all_seeding_paths_fail_raises(self, mock_run):
        mock_run.return_value = MagicMock(returncode=3)
        with self.assertRaises(VenvError):
            bake_venv._ensure_venv_has_pip("/venv/bin/python3")

    @patch("dev_project.bake_venv.time.sleep", return_value=None)
    @patch("dev_project.bake_venv._run_install_subprocess")
    @patch("dev_project.bake_venv.subprocess.run")
    def test_extract_fallback_checks_pip_before_pip_install(
        self, mock_sub, mock_install, _mock_sleep
    ):
        mock_sub.return_value = MagicMock(returncode=0)
        mock_install.side_effect = [
            VenvError("fail", exit_code=1, output="Invalid tar identity"),
            None,
        ]
        pip = PipRunner(
            base_cmd=["uv"],
            pip_extra_args=["--python", "/venv/bin/python3"],
            cwd="/home/odoo",
        )
        pip.install("pypdf2==1.26.0")
        self.assertEqual(
            mock_sub.call_args_list[0].args[0],
            ["/venv/bin/python3", "-c", "import pip"],
        )
        self.assertEqual(mock_install.call_count, 2)


class UvPinTemplateTests(unittest.TestCase):
    """uv 0.13+ cannot extract sdists like PyPDF2==1.26.0; templates pin it."""

    def test_image_templates_pin_uv_below_0_13(self):
        templates = Path(bake_venv.__file__).parent / "templates"
        checked = 0
        for path in sorted(templates.glob("debian_1[23]_dockerfile*")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if "pip install" in line and " uv" in line.replace("'", " "):
                    checked += 1
                    with self.subTest(template=path.name):
                        self.assertIn("'uv>=0.5,<0.13'", line)
        self.assertGreaterEqual(checked, 8)


class UvCacheClearTests(unittest.TestCase):
    def test_clears_current_uv_cache_buckets_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("sdists-v11", "wheels-v8", "simple-v28", "builds-v0",
                         "archive-v0", "git-v0", "interpreter-v4"):
                os.makedirs(os.path.join(tmp, name))
            with patch.dict(os.environ, {"UV_CACHE_DIR": tmp}):
                bake_venv._clear_uv_download_cache()
            self.assertEqual(os.listdir(tmp), ["interpreter-v4"])


class UvInstallArgvTests(unittest.TestCase):
    def test_uv_argv_to_pip_keeps_find_links_drops_link_mode(self):
        converted = _uv_install_argv_to_pip(
            [
                "uv",
                "pip",
                "install",
                "--link-mode=copy",
                "--find-links",
                "/cache/wheels",
                "--python",
                "/venv/bin/python3",
                "pkg==1",
            ]
        )
        self.assertEqual(
            converted,
            [
                "/venv/bin/python3",
                "-m",
                "pip",
                "install",
                "--find-links",
                "/cache/wheels",
                "pkg==1",
            ],
        )

    def test_uv_argv_to_pip_requires_python(self):
        with self.assertRaises(VenvError):
            _uv_install_argv_to_pip(["uv", "pip", "install", "pkg"])

    def test_extract_failure_markers_case_insensitive(self):
        self.assertTrue(_is_uv_extract_failure("INVALID TAR identity"))
        self.assertTrue(_is_uv_extract_failure("failed to EXTRACT archive"))
        self.assertFalse(_is_uv_extract_failure("connection reset"))


class ResolveUseUvTests(unittest.TestCase):
    def test_installer_pip_disables_uv(self):
        with patch.dict(os.environ, {constants.ODPM_VENV_INSTALLER_ENV: "pip"}):
            with patch("dev_project.bake_venv.detect_uv", return_value=True):
                self.assertFalse(resolve_use_uv())

    def test_installer_uv_requires_binary(self):
        with patch.dict(os.environ, {constants.ODPM_VENV_INSTALLER_ENV: "uv"}):
            with patch(
                "dev_project.bake_venv.detect_uv_info",
                return_value={
                    "installed": False,
                    "path": None,
                    "version": None,
                    "error": "Executable 'uv' not found in PATH",
                },
            ):
                with self.assertRaises(VenvError) as ctx:
                    resolve_use_uv()
        self.assertIn("ODPM_VENV_INSTALLER=uv", str(ctx.exception))

    def test_installer_auto_uses_detect(self):
        with patch.dict(os.environ, {constants.ODPM_VENV_INSTALLER_ENV: "auto"}):
            with patch("dev_project.bake_venv.detect_uv", return_value=True) as mock_detect:
                self.assertTrue(resolve_use_uv())
                mock_detect.assert_called_once()

    def test_installer_garbage_warns_and_uses_auto(self):
        with patch.dict(os.environ, {constants.ODPM_VENV_INSTALLER_ENV: "nope"}):
            with patch("dev_project.bake_venv.detect_uv", return_value=False) as mock_detect:
                with patch("dev_project.bake_venv._logger.warning") as mock_warn:
                    self.assertFalse(resolve_use_uv())
        mock_detect.assert_called_once()
        mock_warn.assert_called_once()

    @patch("dev_project.bake_venv._make_pip_runner")
    @patch("dev_project.bake_venv.install_extra_packages")
    @patch("dev_project.bake_venv.install_odoo_requirement_packages")
    @patch("dev_project.bake_venv.bootstrap_packages")
    @patch("dev_project.bake_venv.parse_odoo_requirements", return_value=[])
    @patch("dev_project.bake_venv.activate_venv")
    @patch("dev_project.bake_venv.create_venv")
    def test_install_fresh_respects_installer_pip(
        self,
        mock_create,
        _mock_activate,
        _mock_parse,
        _mock_bootstrap,
        _mock_odoo,
        _mock_extras,
        mock_runner,
    ):
        mock_runner.return_value = MagicMock()
        with patch.dict(os.environ, {constants.ODPM_VENV_INSTALLER_ENV: "pip"}):
            with patch("dev_project.bake_venv.detect_uv", return_value=True):
                install_fresh(_spec())
        mock_create.assert_called_once()
        self.assertFalse(mock_create.call_args.args[1])
        self.assertFalse(mock_runner.call_args.args[1])

    def test_make_pip_runner_uv_targets_venv_python(self):
        spec = _spec(venv_dir="/home/odoo/.venv")
        with patch.dict(os.environ, {"UV_FIND_LINKS": ""}, clear=False):
            with patch(
                "dev_project.bake_venv._uv_find_links_args", return_value=[]
            ):
                runner = _make_pip_runner(spec, use_uv=True)
        self.assertEqual(
            runner.pip_extra_args,
            ["--link-mode=copy", "--python", "/home/odoo/.venv/bin/python3"],
        )

    def test_make_pip_runner_uv_adds_find_links(self):
        spec = _spec(venv_dir="/home/odoo/.venv")
        with patch(
            "dev_project.bake_venv._uv_find_links_args",
            return_value=["--find-links", "/tmp/wheels"],
        ):
            runner = _make_pip_runner(spec, use_uv=True)
        self.assertEqual(
            runner.pip_extra_args,
            [
                "--link-mode=copy",
                "--find-links",
                "/tmp/wheels",
                "--python",
                "/home/odoo/.venv/bin/python3",
            ],
        )

    def test_make_pip_runner_pip_targets_venv_python(self):
        spec = _spec(venv_dir="/home/odoo/.venv")
        runner = _make_pip_runner(spec, use_uv=False)
        self.assertEqual(runner.base_cmd, ["/home/odoo/.venv/bin/python3", "-m"])


class ApplyVenvEnvTests(unittest.TestCase):
    def test_apply_venv_env_sets_virtual_env(self):
        with tempfile.TemporaryDirectory() as venv_dir:
            bin_dir = os.path.join(venv_dir, "bin")
            os.makedirs(bin_dir)
            python_path = os.path.join(bin_dir, "python3")
            Path(python_path).touch()
            apply_venv_env(venv_dir)
            self.assertEqual(os.environ["VIRTUAL_ENV"], venv_dir)
            self.assertTrue(os.environ["PATH"].startswith(bin_dir + os.pathsep))


class ActivateVenvTests(unittest.TestCase):
    @patch("dev_project.bake_venv.apply_venv_env")
    @patch("dev_project.bake_venv._find_file", return_value="/tmp/.venv/bin/activate")
    def test_activate_venv_calls_apply_venv_env(self, _mock_find, mock_apply):
        spec = _spec(venv_dir="/tmp/.venv", python_version="3.12")
        activate_venv(spec)
        mock_apply.assert_called_once_with("/tmp/.venv", python_version="3.12")


class InstallFreshTests(unittest.TestCase):
    @patch("dev_project.bake_venv.install_extra_packages")
    @patch("dev_project.bake_venv.install_odoo_requirement_packages")
    @patch("dev_project.bake_venv.bootstrap_packages")
    @patch("dev_project.bake_venv.parse_odoo_requirements", return_value=["wheel"])
    @patch("dev_project.bake_venv.activate_venv")
    @patch("dev_project.bake_venv.create_venv")
    @patch("dev_project.bake_venv.detect_uv", return_value=False)
    @patch("dev_project.bake_venv.os.chdir")
    def test_install_fresh_does_not_chdir(
        self,
        mock_chdir,
        _mock_uv,
        _mock_create,
        _mock_activate,
        _mock_parse,
        _mock_bootstrap,
        _mock_odoo_reqs,
        _mock_extras,
    ):
        with tempfile.TemporaryDirectory() as project_dir:
            odoo_dir = Path(project_dir) / "odoo"
            odoo_dir.mkdir()
            (odoo_dir / "requirements.txt").write_text("", encoding="utf-8")
            spec = _spec(
                project_dir=project_dir,
                venv_dir=str(Path(project_dir) / ".venv"),
                odoo_requirements_path=str(odoo_dir / "requirements.txt"),
            )
            install_fresh(spec, use_uv=False)
        mock_chdir.assert_not_called()


class CreateVenvTests(unittest.TestCase):
    @patch("dev_project.bake_venv.subprocess.run")
    def test_create_venv_uv_failure_raises_venv_error(self, mock_run):
        mock_run.return_value = MagicMock(returncode=3)
        spec = _spec()

        with self.assertRaises(VenvError) as ctx:
            create_venv(spec, use_uv=True)

        self.assertEqual(ctx.exception.exit_code, 3)
        mock_run.assert_called_once_with(
            ["uv", "venv", spec.venv_dir, "--python", sys.executable],
            cwd=spec.project_dir,
            check=False,
        )


class BakeVenvMainTests(unittest.TestCase):
    @patch("dev_project.bake_venv.install_fresh")
    @patch("dev_project.bake_venv.VenvInstallSpec.from_json_file")
    def test_main_exits_with_venv_error_code(self, mock_from_json, mock_install):

        mock_from_json.return_value = _spec()
        mock_install.side_effect = VenvError("pip failed", exit_code=9)

        with patch.object(bake_venv.sys, "exit") as mock_exit:
            main(["--config", "ci/venv_install.json"])
            mock_exit.assert_called_once_with(9)


class ResolveGeventRequirementTests(unittest.TestCase):
    def test_leaves_pin_unchanged_on_python_313(self):
        self.assertEqual(
            resolve_gevent_requirement("gevent==24.11.1", "3.13"),
            "gevent==24.11.1",
        )

    def test_overrides_broken_pin_on_python_314(self):
        self.assertEqual(
            resolve_gevent_requirement("gevent==24.11.1", "3.14"),
            constants.GEVENT_PACKAGE_FOR_PYTHON_314,
        )

    def test_keeps_newer_pin_on_python_314(self):
        self.assertEqual(
            resolve_gevent_requirement("gevent==26.9.0", "3.14"),
            "gevent==26.9.0",
        )


class PatchOdooRequirementsGeventTests(unittest.TestCase):
    def test_patches_matching_marker_line(self):
        line = (
            "gevent==24.11.1 ; sys_platform != 'win32' and python_version >= '3.13'\n"
        )
        with patch(
            "dev_project.bake_venv.evaluate_marker", return_value=True
        ):
            patched = patch_odoo_requirements_gevent_line(line, "3.14")
        self.assertTrue(
            patched.startswith(constants.GEVENT_PACKAGE_FOR_PYTHON_314 + " ;")
        )

    def test_skips_non_matching_marker_line(self):
        line = (
            "gevent==24.2.1 ; sys_platform != 'win32' and python_version < '3.13'\n"
        )
        with patch(
            "dev_project.bake_venv.evaluate_marker", return_value=False
        ):
            self.assertEqual(
                patch_odoo_requirements_gevent_line(line, "3.14"), line
            )

    def test_materialize_writes_temp_file_when_patched(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "requirements.txt"
            src.write_text(
                "gevent==24.11.1 ; python_version >= '3.13'\nBabel==2.17.0\n",
                encoding="utf-8",
            )
            with patch(
                "dev_project.bake_venv.evaluate_marker", return_value=True
            ):
                path, temp_path = materialize_odoo_requirements_path(
                    str(src), "3.14"
                )
            self.assertIsNotNone(temp_path)
            assert temp_path is not None
            try:
                text = Path(path).read_text(encoding="utf-8")
                self.assertIn(constants.GEVENT_PACKAGE_FOR_PYTHON_314, text)
                self.assertNotIn("gevent==24.11.1", text)
                self.assertIn("Babel==2.17.0", text)
            finally:
                os.unlink(temp_path)


class ResolveLibsassRequirementTests(unittest.TestCase):
    def test_leaves_pin_unchanged_on_python_313(self):
        self.assertEqual(
            resolve_libsass_requirement("libsass==0.22.0", "3.13"),
            "libsass==0.22.0",
        )

    def test_overrides_broken_pin_on_python_314(self):
        self.assertEqual(
            resolve_libsass_requirement("libsass==0.22.0", "3.14"),
            constants.LIBSASS_PACKAGE_FOR_PYTHON_314,
        )

    def test_keeps_newer_pin_on_python_314(self):
        self.assertEqual(
            resolve_libsass_requirement("libsass==0.23.0", "3.14"),
            "libsass==0.23.0",
        )


class PatchOdooRequirementsLibsassTests(unittest.TestCase):
    def test_patches_plain_libsass_line(self):
        line = "libsass==0.22.0\n"
        patched = patch_odoo_requirements_libsass_line(line, "3.14")
        self.assertEqual(patched, constants.LIBSASS_PACKAGE_FOR_PYTHON_314 + "\n")

    def test_materialize_rewrites_gevent_and_libsass(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "requirements.txt"
            src.write_text(
                "gevent==24.11.1 ; python_version >= '3.13'\n"
                "libsass==0.22.0\n"
                "Babel==2.17.0\n",
                encoding="utf-8",
            )
            with patch(
                "dev_project.bake_venv.evaluate_marker", return_value=True
            ):
                path, temp_path = materialize_odoo_requirements_path(
                    str(src), "3.14"
                )
            self.assertIsNotNone(temp_path)
            assert temp_path is not None
            try:
                text = Path(path).read_text(encoding="utf-8")
                self.assertIn(constants.GEVENT_PACKAGE_FOR_PYTHON_314, text)
                self.assertIn(constants.LIBSASS_PACKAGE_FOR_PYTHON_314, text)
                self.assertNotIn("libsass==0.22.0", text)
                self.assertIn("Babel==2.17.0", text)
            finally:
                os.unlink(temp_path)


class InstallOdooRequirementGeventOverrideTests(unittest.TestCase):
    @patch("dev_project.bake_venv._run_install_subprocess")
    def test_install_uses_overridden_gevent_and_patched_requirements(self, mock_run):
        pip = PipRunner(
            base_cmd=["uv"], pip_extra_args=["--link-mode=copy"], cwd="/home/odoo"
        )
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "requirements.txt"
            src.write_text(
                "gevent==24.11.1 ; python_version >= '3.13'\n",
                encoding="utf-8",
            )
            with patch(
                "dev_project.bake_venv.evaluate_marker", return_value=True
            ):
                install_odoo_requirement_packages(
                    ["gevent==24.11.1"],
                    pip,
                    str(src),
                    python_version="3.14",
                )
        install_calls = [call.args[0] for call in mock_run.call_args_list]
        gevent_cmds = [
            cmd
            for cmd in install_calls
            if any(constants.GEVENT_PACKAGE_FOR_PYTHON_314 in part for part in cmd)
        ]
        self.assertTrue(gevent_cmds, msg=f"expected overridden gevent install: {install_calls}")
        req_cmds = [cmd for cmd in install_calls if "-r" in cmd]
        self.assertTrue(req_cmds)
        req_path = req_cmds[0][req_cmds[0].index("-r") + 1]
        self.assertNotEqual(req_path, str(src))


class BuildSpecFromContainerConfigTests(unittest.TestCase):
    def test_reads_flat_container_config_fields(self):
        config = ContainerConfig.from_dict(
            minimal_container_config_dict(
                docker_odoo_dir="/home/odoo/odoo",
                docker_venv_dir="/home/odoo/.venv",
                docker_project_dir="/home/odoo/project",
                requirements_txt=["pre-commit"],
                python_version="3.12",
            )
        )
        spec = build_spec_from_config(config)
        self.assertEqual(spec.project_dir, "/home/odoo/project")
        self.assertEqual(spec.venv_dir, "/home/odoo/.venv")
        self.assertEqual(
            spec.odoo_requirements_path, "/home/odoo/odoo/requirements.txt"
        )
        self.assertEqual(spec.extra_packages, ["pre-commit"])
        self.assertEqual(spec.python_version, "3.12")


if __name__ == "__main__":
    unittest.main()
