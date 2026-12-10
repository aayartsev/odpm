"""Orchestrate deps.lock.json load, apply, collect, verify, and save."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from ..errors import PipelineError
from ..logging import get_module_logger
from .. import constants
from ..translations import _
from ..manifest.locks import (
    LockSource,
    compare_manifest_and_deps_git_locks,
    deps_lock_from_manifest_git_locks,
    developing_git_link_from_bootstrap,
    manifest_git_locks_from_bootstrap,
    resolve_lock_source,
    write_manifest_git_locks_from_deps_lock,
)
from .deps_lock import (
    DepsLock,
    LockEntry,
    apply_lock_entry_to_link,
    canonical_repo_url,
    deps_lock_path,
    entry_for_url,
    is_remote_git_link,
    load_deps_lock,
    lock_kind_for_link,
    repo_url_for_link,
    resolve_lock_commit,
    resolved_checkout_commit,
    save_deps_lock,
    sort_lock_entries,
)

from ..host.ports import BootstrapHandle

if TYPE_CHECKING:
    from .link import HandleOdooProjectLink

_logger = get_module_logger(__name__)


class DepsLockManager:
    def __init__(self, bootstrap: BootstrapHandle) -> None:
        self._bootstrap = bootstrap
        # Prefer duck-typed config attributes so incomplete test stubs keep working;
        # full HostProjectContext assembly is not required for lock orchestration.
        self._path = deps_lock_path(bootstrap.project_dir)
        self._lock: DepsLock | None = None
        self._lock_source = LockSource.DEPS_FILE
        self._apply_mode = False
        self._pinned_urls: set[str] = set()
        policy = getattr(bootstrap, "policy", None)
        self._strict = bool(policy.builds_image()) if policy is not None else False

    @property
    def lock_source(self) -> LockSource:
        return self._lock_source

    @property
    def apply_mode(self) -> bool:
        return self._apply_mode

    def load(self) -> DepsLock | None:
        self._lock_source = resolve_lock_source(self._bootstrap)
        if self._lock_source == LockSource.MANIFEST:
            view = self._bootstrap.manifest_view
            locks = (view.locks if view is not None else None) or {}
            git_locks = locks.get("git") or {}
            if not isinstance(git_locks, dict):
                git_locks = {}
            try:
                self._lock = deps_lock_from_manifest_git_locks(
                    git_locks,
                    platform_git_link=self._bootstrap.project_settings.odoo_git_link,
                    developing_git_link=developing_git_link_from_bootstrap(self._bootstrap),
                    dependency_git_links=list(
                        self._bootstrap.project_settings.dependencies
                    ),
                )
            except ValueError as exc:
                message = str(exc)
                if self._strict:
                    _logger.error(message)
                    raise PipelineError(message, exit_code=1) from exc
                _logger.warning(
                    "%s; falling back to .odpm/deps.lock.json",
                    message,
                )
                self._lock_source = LockSource.DEPS_FILE
                self._lock = load_deps_lock(self._path)
            else:
                _logger.info(_("Loaded git dependency lock from manifest locks.git"))
        else:
            self._lock = load_deps_lock(self._path)
        return self._lock

    def has_platform_lock(self) -> bool:
        return self._lock is not None and self._lock.platform is not None

    def enter_apply_mode(self) -> None:
        if self._lock is None:
            return
        self._apply_mode = True
        if self._lock_source == LockSource.MANIFEST:
            _logger.info(
                _(
                    "Applying git dependency lock from manifest locks.git in odpm.json"
                )
            )
        else:
            _logger.info(
                _("Applying git dependency lock from {PATH}").format(PATH=self._path)
            )

    def apply_to_platform(self, platform: HandleOdooProjectLink) -> None:
        if not self._apply_mode or self._lock is None or self._lock.platform is None:
            return
        entry = self._lock.platform
        apply_lock_entry_to_link(platform, entry)
        self._pinned_urls.add(canonical_repo_url(entry.url))

    def apply_to_developing(self, developing: HandleOdooProjectLink) -> None:
        if not self._apply_mode or self._lock is None or self._lock.developing is None:
            return
        if self._bootstrap.policy.is_developer():
            _logger.info(
                _(
                    "Skipping developing lock apply in developer scenario; "
                    "git state is managed by the developer"
                )
            )
            return
        self._check_stale_developing_entry(developing)
        if not is_remote_git_link(developing):
            return
        entry = self._lock.developing
        apply_lock_entry_to_link(developing, entry)
        self._pinned_urls.add(canonical_repo_url(entry.url))

    def apply_to_dependencies(self, projects: list[HandleOdooProjectLink]) -> None:
        if not self._apply_mode or self._lock is None:
            return
        self._check_seed_coverage()
        self._check_stale_dependency_entries(projects)
        for project in projects:
            project_url = repo_url_for_link(project)
            entry = entry_for_url(self._lock, project_url)
            if entry is None:
                continue
            apply_lock_entry_to_link(project, entry)
            self._pinned_urls.add(canonical_repo_url(entry.url))

    def is_pinned(self, project: HandleOdooProjectLink) -> bool:
        return repo_url_for_link(project) in self._pinned_urls

    def verify_after_checkout(
        self,
        *,
        platform: HandleOdooProjectLink,
        developing: HandleOdooProjectLink,
        dependencies: list[HandleOdooProjectLink],
        skip_platform: bool = False,
    ) -> None:
        if not self._apply_mode or self._lock is None:
            return
        if not skip_platform:
            self._verify_entry(platform, self._lock.platform, label="platform")
        if (
            self._lock.developing is not None
            and is_remote_git_link(developing)
            and not self._bootstrap.policy.is_developer()
        ):
            self._verify_entry(developing, self._lock.developing, label="developing")
        resolved_urls = {repo_url_for_link(project) for project in dependencies}
        for entry in self._lock.dependencies:
            canonical = canonical_repo_url(entry.url)
            if canonical not in resolved_urls:
                continue
            project = self._project_for_url(dependencies, entry.url)
            if project is not None:
                self._verify_entry(project, entry, label=f"dependency {entry.url}")

    def collect_and_save(
        self,
        *,
        developing: HandleOdooProjectLink | None = None,
    ) -> None:
        platform = self._bootstrap.odoo_platform_project
        platform_entry = self._entry_from_project(platform)
        dependency_entries = [
            self._entry_from_project(project)
            for project in self._bootstrap.docker_layout.dependencies_projects
        ]
        developing_entry = None
        if developing is not None and is_remote_git_link(developing):
            developing_entry = self._entry_from_project(developing)

        lock = DepsLock(
            platform=platform_entry,
            developing=developing_entry,
            dependencies=sort_lock_entries(dependency_entries),
            service_sources=self._collect_service_source_entries(),
        )
        save_deps_lock(self._path, lock)
        _logger.info(
            _("Wrote git dependency lock to {PATH}").format(PATH=self._path)
        )
        self._maybe_sync_manifest_git_locks(lock)

    def _sync_manifest_locks_requested(self) -> bool:
        arguments = getattr(self._bootstrap, "arguments", None)
        return bool(getattr(arguments, "sync_manifest_locks", False))

    def _maybe_sync_manifest_git_locks(self, lock: DepsLock) -> None:
        view = self._bootstrap.manifest_view
        is_v2 = (
            view is not None
            and view.manifest_schema == constants.MANIFEST_SCHEMA_V2
        )
        if not self._sync_manifest_locks_requested():
            if is_v2 and self._bootstrap.policy.is_developer():
                _logger.info(
                    _(
                        "Wrote .odpm/deps.lock.json; manifest locks.git unchanged "
                        "(use --sync-manifest-locks with --update-lock)"
                    )
                )
            return
        if not self._bootstrap.policy.is_developer():
            _logger.warning(
                _(
                    "--sync-manifest-locks is only supported in developer scenario; "
                    "manifest locks.git unchanged"
                )
            )
            return
        if not is_v2:
            return
        manifest_path = self._bootstrap.repo_odpm_json
        if write_manifest_git_locks_from_deps_lock(manifest_path, lock):
            _logger.info(
                _("Wrote locks.git to {PATH}").format(PATH=manifest_path)
            )

    def apply_pinned_locks(self) -> None:
        """Apply loaded lock entries to platform, developing, and dependency repos."""
        self.apply_to_platform(self._bootstrap.odoo_platform_project)
        self.apply_to_developing(self._bootstrap.developing_project)
        self.apply_to_dependencies(self._bootstrap.docker_layout.dependencies_projects)

    def collect_and_save_from_config(self) -> None:
        self.collect_and_save(developing=self._bootstrap.developing_project)

    def verify_pinned_checkout(self, *, skip_platform: bool = False) -> None:
        self._warn_manifest_deps_lock_divergence()
        self.verify_after_checkout(
            platform=self._bootstrap.odoo_platform_project,
            developing=self._bootstrap.developing_project,
            dependencies=self._bootstrap.docker_layout.dependencies_projects,
            skip_platform=skip_platform,
        )
        self.verify_service_sources()

    def lock_entries_for_service_sources(self) -> dict[str, LockEntry]:
        if not self._apply_mode or self._lock is None:
            return {}
        return dict(self._lock.service_sources)

    def verify_service_sources(self) -> None:
        if not self._apply_mode or self._lock is None:
            return
        view = self._bootstrap.manifest_view
        declared = (
            dict(view.service_sources)
            if view is not None and view.service_sources
            else {}
        )
        self._check_stale_service_source_entries(declared)
        paths = self._bootstrap.service_source_paths
        for name, entry in self._lock.service_sources.items():
            if name not in declared:
                continue
            git_link = declared[name].strip()
            if git_link.startswith("file://"):
                project_path = paths.get(name)
                if not project_path:
                    continue
                link = self._bootstrap.handle_git_link(git_link, materialize=False)
                link.project_path = project_path
                self._verify_entry(link, entry, label=f"service_source {name}")
                continue
            project_path = paths.get(name)
            if not project_path:
                self._report_issue(
                    f"service_sources.{name} is locked but was not materialized; "
                    "run prepare without --no-git-update"
                )
                continue
            link = self._bootstrap.handle_git_link(git_link, materialize=False)
            link.project_path = project_path
            link.dir_to_clone = os.path.dirname(project_path)
            self._verify_entry(link, entry, label=f"service_source {name}")

    def _warn_manifest_deps_lock_divergence(self) -> None:
        if self._lock_source != LockSource.MANIFEST:
            return
        if not os.path.isfile(self._path):
            return
        try:
            file_lock = load_deps_lock(self._path)
        except ValueError:
            return
        divergences = compare_manifest_and_deps_git_locks(
            manifest_git_locks_from_bootstrap(self._bootstrap),
            file_lock,
        )
        for detail in divergences:
            _logger.warning(
                _("manifest locks.git vs deps.lock.json differ: {DETAIL}").format(
                    DETAIL=detail
                )
            )
        if divergences:
            _logger.warning(
                _(
                    "Canonical git pins: odpm.json locks.git; run --update-lock to "
                    "refresh .odpm/deps.lock.json."
                )
            )

    def _entry_from_project(self, project: HandleOdooProjectLink) -> LockEntry:
        commit = resolve_lock_commit(project)
        branch = project.branch if project.branch_explicit else None
        return LockEntry(
            url=repo_url_for_link(project),
            commit=commit,
            branch=branch,
            kind=lock_kind_for_link(project),
        )

    def _collect_service_source_entries(self) -> dict[str, LockEntry]:
        view = self._bootstrap.manifest_view
        sources = view.service_sources if view is not None else None
        if not sources:
            return {}
        paths = self._bootstrap.service_source_paths
        entries: dict[str, LockEntry] = {}
        for name, git_link in sources.items():
            link_text = git_link.strip()
            if not link_text:
                continue
            project_path = paths.get(name)
            if not project_path:
                continue
            link = self._bootstrap.handle_git_link(link_text, materialize=False)
            link.project_path = project_path
            if link_text.startswith("file://"):
                entries[name] = LockEntry(
                    url=canonical_repo_url(link_text),
                    commit=resolve_lock_commit(link),
                    branch=link.branch if link.branch_explicit else None,
                    kind=lock_kind_for_link(link),
                )
                continue
            if not is_remote_git_link(link):
                continue
            entries[name] = self._entry_from_project(link)
        return entries

    def _check_stale_service_source_entries(
        self,
        declared: dict[str, str],
    ) -> None:
        if self._lock is None:
            return
        declared_names = set(declared)
        for name in self._lock.service_sources:
            if name not in declared_names:
                self._report_issue(
                    f"deps.lock.json lists stale service_sources.{name!r} "
                    "that is not in manifest service_sources; run --update-lock"
                )
        for name in declared_names:
            if name not in self._lock.service_sources:
                self._report_issue(
                    f"manifest service_sources.{name!r} is missing from "
                    "deps.lock.json; run --update-lock and commit the lock file"
                )

    def _check_seed_coverage(self) -> None:
        if self._lock is None:
            return
        for seed_url in self._bootstrap.seed_dependency_urls():
            if entry_for_url(self._lock, seed_url) is None:
                self._report_issue(
                    f"Seed dependency {seed_url!r} is missing from deps.lock.json; "
                    "run --update-lock and commit the lock file"
                )

    def _check_stale_dependency_entries(
        self, projects: list[HandleOdooProjectLink]
    ) -> None:
        if self._lock is None:
            return
        resolved_urls = {repo_url_for_link(project) for project in projects}
        for entry in self._lock.dependencies:
            canonical = canonical_repo_url(entry.url)
            if canonical not in resolved_urls:
                self._report_issue(
                    f"deps.lock.json lists stale dependency {entry.url!r} "
                    "that is not in the resolved dependency graph; run --update-lock"
                )

    def _check_stale_developing_entry(
        self, developing: HandleOdooProjectLink
    ) -> None:
        if self._lock is None or self._lock.developing is None:
            return
        lock_url = canonical_repo_url(self._lock.developing.url)
        if not is_remote_git_link(developing):
            self._report_issue(
                f"deps.lock.json lists developing {self._lock.developing.url!r} "
                "but the project no longer uses a remote git developing link; "
                "run --update-lock"
            )
            return
        developing_url = repo_url_for_link(developing)
        if developing_url != lock_url:
            self._report_issue(
                f"deps.lock.json lists developing {self._lock.developing.url!r} "
                f"but the project uses {developing.project_link!r}; run --update-lock"
            )

    def _verify_entry(
        self,
        project: HandleOdooProjectLink,
        entry: LockEntry | None,
        *,
        label: str,
    ) -> None:
        if entry is None:
            return
        try:
            current = resolved_checkout_commit(project, entry)
        except RuntimeError as error:
            self._report_issue(f"Cannot verify {label} lock entry: {error}")
            return
        if current != entry.commit:
            self._report_issue(
                f"Lock drift for {label}: deps.lock has {entry.commit[:12]}, "
                f"checkout resolved {current[:12]}"
            )

    @staticmethod
    def _project_for_url(
        projects: list[HandleOdooProjectLink], url: str
    ) -> HandleOdooProjectLink | None:
        target = canonical_repo_url(url)
        for project in projects:
            if repo_url_for_link(project) == target:
                return project
        return None

    def _report_issue(self, message: str) -> None:
        if self._strict:
            _logger.error(message)
            raise PipelineError(message, exit_code=1)
        _logger.warning(message)
