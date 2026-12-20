"""Shared virtualenv installation for dev container and CI image bake."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from dataclasses import asdict, dataclass, field
from typing import Any

try:
    from packaging.markers import Marker, default_environment
    from packaging.version import InvalidVersion, Version
except ImportError:
    from pip._vendor.packaging.markers import Marker, default_environment
    from pip._vendor.packaging.version import InvalidVersion, Version

from . import constants
from .container_config import ContainerConfig
from .inside_docker_app.exceptions import VenvError
from .logging import get_module_logger


_logger = get_module_logger(__name__)

UV_PIP_INSTALL_OPTIONS = ("--link-mode=copy",)
_GEVENT_REQ_RE = re.compile(r"^gevent\s*(==|>=|<=|~=|!=|>|<)?\s*([^\s;]+)?", re.I)
_LIBSASS_REQ_RE = re.compile(r"^libsass\s*(==|>=|<=|~=|!=|>|<)?\s*([^\s;]+)?", re.I)


def venv_python_path(venv_dir: str) -> str:
    return os.path.join(venv_dir, "bin", "python3")


def apply_venv_env(venv_dir: str, *, python_version: str | None = None) -> str:
    """Expose venv on PATH/VIRTUAL_ENV for pip/uv; return venv python path."""
    python_path = venv_python_path(venv_dir)
    bin_dir = os.path.dirname(python_path)
    os.environ["VIRTUAL_ENV"] = venv_dir
    os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    if python_version is not None:
        lib_path = os.path.join(
            venv_dir, "lib", f"python{python_version}", "site-packages"
        )
        if lib_path not in sys.path:
            sys.path.insert(1, lib_path)
    return python_path


@dataclass
class VenvInstallSpec:
    project_dir: str
    venv_dir: str
    odoo_requirements_path: str
    extra_packages: list[str]
    python_version: str
    bootstrap_packages: list[str] = field(default_factory=list)
    lock_file_path: str | None = None
    lock_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VenvInstallSpec:
        return cls(
            project_dir=data["project_dir"],
            venv_dir=data["venv_dir"],
            odoo_requirements_path=data["odoo_requirements_path"],
            extra_packages=list(data.get("extra_packages") or []),
            python_version=data["python_version"],
            bootstrap_packages=list(data.get("bootstrap_packages") or []),
            lock_file_path=data.get("lock_file_path"),
            lock_hash=data.get("lock_hash"),
        )

    @classmethod
    def from_json_file(cls, path: str) -> VenvInstallSpec:
        with open(path) as config_file:
            return cls.from_dict(json.load(config_file))


_INSTALL_ATTEMPTS = 3
_INSTALL_BACKOFF_SEC = (1.0, 2.0, 4.0)
_UV_EXTRACT_FAILURE_MARKERS = (
    "invalid tar",
    "failed to extract",
    "invalid tar identity",
)


_UV_CACHE_BUCKET_RE = re.compile(
    r"^(archive|builds|git|sdists|simple|wheels)-v\d+$"
)


def _uv_cache_dir() -> str:
    override = os.environ.get("UV_CACHE_DIR", "").strip()
    if override:
        return override
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg:
        return os.path.join(xdg, "uv")
    return os.path.join(os.path.expanduser("~"), ".cache", "uv")


def _clear_uv_download_cache() -> None:
    """Best-effort wipe of uv download/http cache after a bad extract."""
    cache_root = _uv_cache_dir()
    if not os.path.isdir(cache_root):
        return
    # uv bumps the numeric suffix when its cache layout changes (sdists-v11,
    # wheels-v8, simple-v28, …), so match by prefix instead of fixed names.
    for name in sorted(os.listdir(cache_root)):
        if not _UV_CACHE_BUCKET_RE.match(name):
            continue
        path = os.path.join(cache_root, name)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
            _logger.info("Cleared uv cache directory %s", path)


@dataclass(frozen=True)
class PipRunner:
    base_cmd: list[str]
    pip_extra_args: list[str]
    cwd: str

    def install(self, *packages: str) -> None:
        if not packages:
            return
        cmd = [*self.base_cmd, "pip", "install", *self.pip_extra_args, *packages]
        _run_install_with_retries(cmd, cwd=self.cwd)

    def install_requirements(self, requirements_path: str) -> None:
        cmd = [
            *self.base_cmd,
            "pip",
            "install",
            *self.pip_extra_args,
            "-r",
            requirements_path,
        ]
        _run_install_with_retries(cmd, cwd=self.cwd)

    def install_gevent(self, package: str) -> None:
        gevent_spec = package.replace("<", "=").replace(">", "=")
        cmd = [
            *self.base_cmd,
            "pip",
            "install",
            *self.pip_extra_args,
            gevent_spec,
            "--no-build-isolation",
        ]
        _run_install_with_retries(cmd, cwd=self.cwd)


def _python_version_tuple(python_version: str) -> tuple[int, int]:
    parts = str(python_version).strip().split(".")
    try:
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except (TypeError, ValueError, IndexError):
        return 0, 0


def _gevent_requirement_version(package: str) -> Version | None:
    match = _GEVENT_REQ_RE.match(package.strip())
    if not match or not match.group(2):
        return None
    try:
        return Version(match.group(2))
    except InvalidVersion:
        return None


def resolve_gevent_requirement(package: str, python_version: str) -> str:
    """Rewrite Odoo gevent pins that cannot build on Python 3.14+."""
    stripped = package.strip()
    if not stripped.lower().startswith("gevent"):
        return package
    if _python_version_tuple(python_version) < (3, 14):
        return package
    current = _gevent_requirement_version(stripped)
    floor = _gevent_requirement_version(constants.GEVENT_PACKAGE_FOR_PYTHON_314)
    if current is not None and floor is not None and current >= floor:
        return package
    if stripped != constants.GEVENT_PACKAGE_FOR_PYTHON_314:
        _logger.warning(
            "Overriding Odoo gevent pin %s -> %s for Python %s",
            stripped,
            constants.GEVENT_PACKAGE_FOR_PYTHON_314,
            python_version,
        )
    return constants.GEVENT_PACKAGE_FOR_PYTHON_314


def _rewrite_requirement_package_line(
    line: str,
    *,
    python_version: str,
    package_prefix: str,
    resolve,
) -> str:
    """Rewrite a requirements line for a named package when its marker matches."""
    if _python_version_tuple(python_version) < (3, 14):
        return line
    raw = line.rstrip("\n")
    stripped = raw.strip()
    if not stripped or stripped.startswith("#"):
        return line
    data = raw.split(";", 1)
    package_part = data[0].split("#")[0].strip()
    if not package_part.lower().startswith(package_prefix):
        return line
    if len(data) > 1:
        condition = data[1].split("#")[0].strip()
        if condition and not evaluate_marker(condition):
            return line
    resolved = resolve(package_part, python_version)
    if resolved == package_part:
        return line
    newline = "\n" if line.endswith("\n") else ""
    marker_idx = raw.find(";")
    if marker_idx >= 0:
        prefix_end = marker_idx
        while prefix_end > 0 and raw[prefix_end - 1].isspace():
            prefix_end -= 1
        return f"{resolved}{raw[prefix_end:]}{newline}"
    return f"{resolved}{newline}"


def patch_odoo_requirements_gevent_line(line: str, python_version: str) -> str:
    """Rewrite a single requirements line when its gevent marker matches."""
    return _rewrite_requirement_package_line(
        line,
        python_version=python_version,
        package_prefix="gevent",
        resolve=resolve_gevent_requirement,
    )


def _libsass_requirement_version(package: str) -> Version | None:
    match = _LIBSASS_REQ_RE.match(package.strip())
    if not match or not match.group(2):
        return None
    try:
        return Version(match.group(2))
    except InvalidVersion:
        return None


def resolve_libsass_requirement(package: str, python_version: str) -> str:
    """Rewrite Odoo libsass pins that cannot build on Python 3.14+."""
    stripped = package.strip()
    if not stripped.lower().startswith("libsass"):
        return package
    if _python_version_tuple(python_version) < (3, 14):
        return package
    current = _libsass_requirement_version(stripped)
    floor = _libsass_requirement_version(constants.LIBSASS_PACKAGE_FOR_PYTHON_314)
    if current is not None and floor is not None and current >= floor:
        return package
    if stripped != constants.LIBSASS_PACKAGE_FOR_PYTHON_314:
        _logger.warning(
            "Overriding Odoo libsass pin %s -> %s for Python %s",
            stripped,
            constants.LIBSASS_PACKAGE_FOR_PYTHON_314,
            python_version,
        )
    return constants.LIBSASS_PACKAGE_FOR_PYTHON_314


def patch_odoo_requirements_libsass_line(line: str, python_version: str) -> str:
    """Rewrite a single requirements line when its libsass marker matches."""
    return _rewrite_requirement_package_line(
        line,
        python_version=python_version,
        package_prefix="libsass",
        resolve=resolve_libsass_requirement,
    )


def patch_odoo_requirements_python314_line(line: str, python_version: str) -> str:
    """Apply all Python 3.14+ Odoo requirements pin rewrites to one line."""
    line = patch_odoo_requirements_gevent_line(line, python_version)
    return patch_odoo_requirements_libsass_line(line, python_version)


def materialize_odoo_requirements_path(
    requirements_path: str, python_version: str
) -> tuple[str, str | None]:
    """Return (path_for_install, temp_path_to_delete_or_None)."""
    if _python_version_tuple(python_version) < (3, 14):
        return requirements_path, None
    with open(requirements_path, encoding="utf-8") as reader:
        original = reader.readlines()
    patched = [
        patch_odoo_requirements_python314_line(line, python_version)
        for line in original
    ]
    if patched == original:
        return requirements_path, None
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix="-odoo-requirements.txt",
        delete=False,
    )
    with handle:
        handle.writelines(patched)
    return handle.name, handle.name


def get_venv_bootstrap_packages(python_version: str) -> list[str]:
    return constants.VENV_BOOTSTRAP_PACKAGES.get(
        python_version,
        constants.DEFAULT_VENV_BOOTSTRAP + ["setuptools"],
    )


def resolve_bootstrap_packages(spec: VenvInstallSpec) -> list[str]:
    if spec.bootstrap_packages:
        return spec.bootstrap_packages
    return get_venv_bootstrap_packages(spec.python_version)


def detect_uv_info() -> dict[str, Any]:
    uv_path = shutil.which("uv")
    if not uv_path:
        return {
            "installed": False,
            "path": None,
            "version": None,
            "error": "Executable 'uv' not found in PATH",
        }
    try:
        result = subprocess.run(
            [uv_path, "--version"],
            capture_output=True,
            text=True,
            check=True,
            timeout=3,
        )
        return {
            "installed": True,
            "path": uv_path,
            "version": result.stdout.strip(),
            "error": None,
        }
    except subprocess.TimeoutExpired:
        return {
            "installed": False,
            "path": uv_path,
            "version": None,
            "error": "uv timed out during --version execution",
        }
    except subprocess.CalledProcessError as exc:
        return {
            "installed": False,
            "path": uv_path,
            "version": None,
            "error": f"uv returned error: {exc.stderr.strip()}",
        }
    except Exception as exc:
        return {
            "installed": False,
            "path": uv_path,
            "version": None,
            "error": str(exc),
        }


def detect_uv() -> bool:
    return bool(detect_uv_info().get("installed"))


def resolve_use_uv() -> bool:
    """Resolve whether install/create should use uv (``ODPM_VENV_INSTALLER``)."""
    raw = (os.environ.get(constants.ODPM_VENV_INSTALLER_ENV) or "").strip().lower()
    if raw and raw not in constants.VENV_INSTALLER_VALUES:
        _logger.warning(
            "Invalid %s=%r (use auto, uv, pip); using auto",
            constants.ODPM_VENV_INSTALLER_ENV,
            raw,
        )
        raw = constants.VENV_INSTALLER_AUTO
    if raw == constants.VENV_INSTALLER_PIP:
        return False
    if raw == constants.VENV_INSTALLER_UV:
        info = detect_uv_info()
        if not info.get("installed"):
            detail = info.get("error") or "Executable 'uv' not found in PATH"
            raise VenvError(
                f"{constants.ODPM_VENV_INSTALLER_ENV}=uv but uv is unavailable: "
                f"{detail}"
            )
        return True
    return detect_uv()


def evaluate_marker(condition_text: str) -> bool:
    marker = Marker(condition_text)
    return marker.evaluate(default_environment())


def parse_odoo_requirements(requirements_path: str) -> list[str]:
    packages = ["wheel"]
    with open(requirements_path) as requirements_file:
        for line in requirements_file.readlines():
            data = line.split(";")
            if len(data) == 1:
                package = data[0].split("#")[0].strip()
                if package:
                    packages.append(package)
                continue
            package_version, condition_text = data
            condition_text = condition_text.split("#")[0].strip()
            if evaluate_marker(condition_text):
                packages.append(package_version.strip())
    return packages


def _uv_find_links_args() -> list[str]:
    """Prefer local wheels when present (uv cannot extract some old sdists)."""
    args: list[str] = []
    seen: set[str] = set()
    candidates: list[str] = []
    env_links = (os.environ.get("UV_FIND_LINKS") or "").strip()
    if env_links:
        candidates.extend(part for part in env_links.split(":") if part.strip())
    home_wheels = os.path.join(os.path.expanduser("~"), ".cache", "wheels")
    candidates.append(home_wheels)
    for path in candidates:
        path = os.path.abspath(path)
        if path in seen:
            continue
        seen.add(path)
        if not os.path.isdir(path):
            continue
        try:
            has_wheel = any(name.endswith(".whl") for name in os.listdir(path))
        except OSError:
            continue
        if has_wheel:
            args.extend(["--find-links", path])
    return args


def _make_pip_runner(spec: VenvInstallSpec, use_uv: bool) -> PipRunner:
    venv_python = venv_python_path(spec.venv_dir)
    if use_uv:
        return PipRunner(
            base_cmd=["uv"],
            pip_extra_args=[
                *UV_PIP_INSTALL_OPTIONS,
                *_uv_find_links_args(),
                "--python",
                venv_python,
            ],
            cwd=spec.project_dir,
        )
    return PipRunner(
        base_cmd=[venv_python, "-m"],
        pip_extra_args=[],
        cwd=spec.project_dir,
    )


def _is_uv_extract_failure(output: str) -> bool:
    lowered = (output or "").lower()
    return any(marker in lowered for marker in _UV_EXTRACT_FAILURE_MARKERS)


def _uv_install_argv_to_pip(argv: list[str]) -> list[str]:
    """Map ``uv pip install …`` argv to ``venv_python -m pip install …``."""
    if not argv or argv[0] != "uv":
        raise VenvError(f"Cannot convert non-uv install argv: {' '.join(argv)}")
    venv_python: str | None = None
    rest: list[str] = []
    i = 1
    while i < len(argv):
        token = argv[i]
        if token == "--python":
            if i + 1 >= len(argv):
                raise VenvError("uv install argv missing --python value")
            venv_python = argv[i + 1]
            i += 2
            continue
        if token.startswith("--link-mode"):
            if token == "--link-mode":
                i += 2
            else:
                i += 1
            continue
        rest.append(token)
        i += 1
    if not venv_python:
        raise VenvError(
            "uv install argv missing --python; cannot fall back to pip"
        )
    if len(rest) < 2 or rest[0] != "pip" or rest[1] != "install":
        raise VenvError(
            f"Unexpected uv install argv after strip: {' '.join(rest)}"
        )
    return [venv_python, "-m", "pip", "install", *rest[2:]]


def _run_subprocess(cmd: list[str], *, cwd: str) -> None:
    result = subprocess.run(cmd, cwd=cwd, check=False)
    if result.returncode != 0:
        rendered = " ".join(cmd)
        _logger.error("Command failed (exit %s): %s", result.returncode, rendered)
        raise VenvError(
            f"Command failed (exit {result.returncode}): {rendered}",
            exit_code=result.returncode,
        )


def _run_install_subprocess(cmd: list[str], *, cwd: str) -> None:
    """Run install with live stdout tee and capture for extract detection."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    chunks: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        chunks.append(line)
        sys.stdout.write(line)
        sys.stdout.flush()
    returncode = proc.wait()
    output = "".join(chunks)
    if returncode != 0:
        rendered = " ".join(cmd)
        _logger.error("Command failed (exit %s): %s", returncode, rendered)
        raise VenvError(
            f"Command failed (exit {returncode}): {rendered}",
            exit_code=returncode,
            output=output,
        )


def _ensure_venv_has_pip(venv_python: str) -> None:
    """Make sure ``venv_python -m pip`` works; ``uv venv`` creates venvs without pip."""
    probe = subprocess.run(
        [venv_python, "-c", "import pip"],
        check=False,
        capture_output=True,
    )
    if probe.returncode == 0:
        return
    _logger.warning(
        "venv has no pip; seeding via ensurepip: %s -m ensurepip --upgrade",
        venv_python,
    )
    seeded = subprocess.run(
        [venv_python, "-m", "ensurepip", "--upgrade"],
        check=False,
        capture_output=True,
    )
    if seeded.returncode == 0:
        return
    _logger.warning(
        "ensurepip failed (exit %s); trying uv pip install pip", seeded.returncode
    )
    uv_seed = subprocess.run(
        ["uv", "pip", "install", "--python", venv_python, "pip"],
        check=False,
        capture_output=True,
    )
    if uv_seed.returncode != 0:
        raise VenvError(
            f"Cannot seed pip into venv (ensurepip exit {seeded.returncode}, "
            f"uv pip install pip exit {uv_seed.returncode})",
            exit_code=uv_seed.returncode or seeded.returncode or 1,
        )


def _run_install_with_retries(cmd: list[str], *, cwd: str) -> None:
    """Retry pip/uv install on transient failures; pip once on uv extract errors."""
    last_error: VenvError | None = None
    use_uv = bool(cmd) and cmd[0] == "uv"
    for attempt in range(1, _INSTALL_ATTEMPTS + 1):
        try:
            _run_install_subprocess(cmd, cwd=cwd)
            return
        except VenvError as exc:
            last_error = exc
            rendered = " ".join(cmd)
            _logger.warning(
                "Install attempt %s/%s failed (exit %s): %s",
                attempt,
                _INSTALL_ATTEMPTS,
                exc.exit_code,
                rendered,
            )
            if use_uv and _is_uv_extract_failure(exc.output or ""):
                pip_cmd = _uv_install_argv_to_pip(cmd)
                _ensure_venv_has_pip(pip_cmd[0])
                _logger.warning(
                    "uv extract failed; retrying with pip: %s",
                    " ".join(pip_cmd),
                )
                _run_install_subprocess(pip_cmd, cwd=cwd)
                return
            if attempt >= _INSTALL_ATTEMPTS:
                break
            _clear_uv_download_cache()
            delay = _INSTALL_BACKOFF_SEC[min(attempt - 1, len(_INSTALL_BACKOFF_SEC) - 1)]
            time.sleep(delay)
    assert last_error is not None
    raise last_error


def run_pip_command(
    command: str | list[str],
    *,
    cwd: str | None = None,
    venv_dir: str | None = None,
) -> None:
    """Run a pip/uv argv list (or legacy shell-less string) for callers outside bake."""
    argv = shlex.split(command) if isinstance(command, str) else list(command)
    workdir = cwd if cwd is not None else os.getcwd()
    if venv_dir is not None:
        apply_venv_env(venv_dir)
    _run_subprocess(argv, cwd=workdir)


def create_venv(spec: VenvInstallSpec, use_uv: bool) -> None:
    if not use_uv:
        env = venv.EnvBuilder(with_pip=True)
        env.create(spec.venv_dir)
        return
    result = subprocess.run(
        ["uv", "venv", spec.venv_dir, "--python", sys.executable],
        cwd=spec.project_dir,
        check=False,
    )
    if result.returncode != 0:
        message = f"uv venv failed (exit {result.returncode})"
        _logger.error(message)
        raise VenvError(message, exit_code=result.returncode)


def activate_venv(spec: VenvInstallSpec) -> None:
    activate_path = _find_file(spec.venv_dir, "activate")
    if not activate_path:
        message = f"activate script not found under {spec.venv_dir}"
        _logger.error(message)
        raise VenvError(message)
    apply_venv_env(spec.venv_dir, python_version=spec.python_version)


def _find_file(start_dir: str, pattern: str) -> str:
    for root, _dirs, files in os.walk(start_dir):
        for name in files:
            if pattern in name:
                return os.path.join(root, name)
    return ""


def bootstrap_packages(spec: VenvInstallSpec, pip: PipRunner) -> None:
    for package in resolve_bootstrap_packages(spec):
        pip.install(package)


def install_odoo_requirement_packages(
    packages: list[str],
    pip: PipRunner,
    requirements_path: str,
    *,
    python_version: str,
) -> None:
    for package in packages:
        if "gevent" in package:
            pip.install_gevent(resolve_gevent_requirement(package, python_version))
    install_path, temp_path = materialize_odoo_requirements_path(
        requirements_path, python_version
    )
    try:
        pip.install_requirements(install_path)
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
    for package in constants.ODOO_VENV_IMPLICIT_PACKAGES:
        pip.install(package)


def install_extra_packages(extra_packages: list[str], pip: PipRunner) -> None:
    for package in extra_packages:
        package = package.strip()
        if package:
            pip.install(package)


def install_fresh(
    spec: VenvInstallSpec,
    *,
    use_uv: bool | None = None,
    lock_file_path: str | None = None,
    lock_hash: str | None = None,
) -> None:
    if use_uv is None:
        use_uv = resolve_use_uv()
    pip = _make_pip_runner(spec, use_uv)
    create_venv(spec, use_uv)
    activate_venv(spec)
    odoo_packages = parse_odoo_requirements(spec.odoo_requirements_path)
    bootstrap_packages(spec, pip)
    install_odoo_requirement_packages(
        odoo_packages,
        pip,
        spec.odoo_requirements_path,
        python_version=spec.python_version,
    )
    install_extra_packages(spec.extra_packages, pip)
    if lock_file_path and lock_hash is not None:
        with open(lock_file_path, "w") as lock_file:
            lock_file.write(lock_hash)


def build_spec_from_config(config: ContainerConfig) -> VenvInstallSpec:
    """Build install spec from flat container runtime config (not host AssembledProject)."""
    odoo_requirements_path = os.path.join(
        config.docker_odoo_dir, "requirements.txt"
    )
    return VenvInstallSpec(
        project_dir=config.docker_project_dir,
        venv_dir=config.docker_venv_dir,
        odoo_requirements_path=odoo_requirements_path,
        extra_packages=list(config.requirements_txt),
        python_version=config.python_version,
        bootstrap_packages=get_venv_bootstrap_packages(config.python_version),
    )


def write_ci_venv_install_spec(context_dir: str, spec: VenvInstallSpec) -> str:
    config_path = os.path.join(context_dir, constants.CI_VENV_INSTALL_JSON)
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w") as config_file:
        json.dump(spec.to_dict(), config_file, indent=2, ensure_ascii=False)
        config_file.write("\n")
    return config_path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Install Odoo virtualenv (CI bake)")
    parser.add_argument(
        "--config",
        required=True,
        help="Path to venv_install.json (VenvInstallSpec)",
    )
    args = parser.parse_args(argv)
    try:
        spec = VenvInstallSpec.from_json_file(args.config)
        install_fresh(
            spec,
            lock_file_path=spec.lock_file_path,
            lock_hash=spec.lock_hash,
        )
    except VenvError as exc:
        sys.exit(exc.exit_code)


if __name__ == "__main__":
    main()
