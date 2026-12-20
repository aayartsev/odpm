# Changelog

All notable changes to **odpm** (Odoo Developer Project Manager) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [Unreleased]

### Added

- **Scenario `cluster` for one-pod-per-tenant Kubernetes deployments (ADR-031)** — `ODPM_SCENARIO=cluster` builds the same layered image as `ci` (same allowed commands, default name `…-cluster:latest`), but the image contains no passwords: database, Odoo master, and administrator passwords are stripped, `secrets.json` is not baked, and the build stops if a known secret value is found in the build context. At pod start odpm reads `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD` and `PGDATABASE`, checks only the tenant database (no login to `postgres`), initializes an empty database in place without `CREATE DATABASE` under an advisory lock (several pods may start at once), refuses a partially initialized database, takes secrets from `ODOO_ADMIN_PASSWD[_FILE]` / `ODPM_DB_ADMIN_LOGIN[_FILE]` / `ODPM_DB_ADMIN_PASSWORD[_FILE]`, applies `/etc/odoo/conf.d/*.conf`, writes the effective `odoo.conf` to `/tmp/odpm`, and execs Odoo as PID 1 (clean `SIGTERM`). Cluster `odoo.conf`: empty `db_*` and `dbfilter`, `list_db = False`, `http_interface = 0.0.0.0`, `proxy_mode = True`, `db_maxconn = 8`, log to stdout; on Odoo 20+ `db_system` points at the tenant database. Exit codes: 10 PostgreSQL unavailable / init lock timeout, 11 login failed, 12 tenant database missing, 13 partial database, 14 invalid pod configuration. Docs: `scenarios/cluster.md`, `odoo-conf`, `env-dotenv`, `cli`, ADR-031. Tests: `test_cluster_scenario`, opt-in `tests.integration.test_cluster_postgres`.
- **Cluster instance modes `shared` / `single` and the `bootstrap_only` job (ADR-031)** — `ODPM_INSTANCE_MODE=shared` runs one Odoo (16+) for every tenant database of the project role: no `-d`, `dbfilter = ^%d$` (override only via `ODPM_DBFILTER`), no `db_user` in `odoo.conf`, login to `postgres` checked at start, `workers = 2` and `gevent_port = 8072` unless the manifest or `conf.d` set them (the bake records manifest `options` keys in the new optional container config field `odoo_conf_manifest_keys`). `single` keeps the one-pod-per-tenant behaviour. Without the variable the mode follows `-d` / `PGDATABASE`, with a warning. `ODPM_RUN_MODE=bootstrap_only` prepares the database named by `-d` and exits without starting the server: initializes an empty database, installs missing `ODPM_INIT_MODULES`, updates `ODPM_UPDATE_MODULES` (`all` or a list) through `ir.module.module` under the init lock, waiting for running cron jobs (`ODPM_DB_INIT_LOCK_TIMEOUT`). Module names are checked against the image addons before PostgreSQL is contacted. New exit code 15 (install/update did not complete); PostgreSQL errors during it exit 10, a full disk exits 1. One start log line shows modes, `PG*` sources, websocket port and masked options; odpm masks passwords (including tracebacks) in its own log. Docs: `scenarios/cluster.md`, `scenarios/scaling.md`, `deploy-marker`, ADR-031, `contributing/tests.md`. Tests: `test_cluster_modes`, `test_cluster_scenario`, opt-in `tests.integration.test_cluster_postgres`.

### Changed

- **Refused database CONNECT exits 11 in every scenario** — `permission denied for database` (SQLSTATE `42501` first, then the message text) is reported as a login error with exit code 11 instead of 1 during the container PostgreSQL wait. Tests: `test_cluster_modes`.

- **Container PostgreSQL wait exit codes in every scenario** — the bootstrap now exits with 10 when PostgreSQL does not come up in time, 11 on authentication errors, and 12 when a required database is missing (previously 1). Tests: `test_postgres_waiter`, `test_container_bootstrap`.

- **App layer Dockerfile without `RUN mkdir /run/odpm`** — `dockerfile_app` creates `/run/odpm` via `COPY …/config.json` with `--chown` (no root `RUN`), so kaniko app misses skip expensive full-filesystem snapshots around mkdir. Monolithic `dockerfile_ci` unchanged. Docs: ADR-027, `scenarios/ci.md`. Tests: `test_bake_venv_e2e`.
- **Sources change check by layer input blocks (ADR-027)** — in scenario `ci`, `prepare --stop-after sources` / prepare under `image … ensure` compare fingerprints + presence before creating the Odoo tree (`sources_change_check`): platform hit → noop `git.materialize_platform`; `requirements.txt` hash for venv from disk or bare `git show`; deps hit/absent → noop materialize deps; checkout/links skip platform addons without a tree. Fail-soft → full materialize; `ODPM_FORCE_FULL_SOURCES=1` forces full. Docs: ADR-027, `scenarios/ci.md`, `prepare-zones.md`. Tests: `test_source_plan`.
- **Layer ensure progress logs on miss** — after `miss — building`, INFO lines mark parent base (platform), context reset/copy, and image build start/finish with elapsed seconds so slow NFS copies are not mistaken for a hang. Hit paths stay quiet. Docs: `scenarios/ci.md`. Tests: `test_image_layers`.
- **Breaking: separate CI `venv` layer + thin build contexts (ADR-027)** — stack is `base → platform → venv → [deps] → app` (`lint` still `FROM` platform). Platform no longer runs `bake_venv`; use `odpm image venv ensure` (or `odpm build`). Pip/lock changes miss `venv` without rebuilding the Odoo tree. Each miss copies only the trees that layer needs under `.odpm/*-build-context`. Old `cache-platform-*` tags that baked venv inside platform are not valid parents for deps/app. Docs: ADR-027, `scenarios/ci.md`, `cli.md`. Tests: `test_image_layers`, `test_cli_image`, `test_bake_venv_e2e`.

### Fixed

- **uv→pip fallback works in a `uv venv`; `uv` pinned below 0.13 in image templates** — `uv venv` creates an environment without `pip`, so the extract→pip fallback failed with `No module named pip`. Before the fallback odpm now checks `import pip` in the venv and, if missing, seeds it with `python -m ensurepip --upgrade`, then `uv pip install pip`. Image templates (`debian_12`/`debian_13`: base, `_full`, `_medium`, `_ci`) install `'uv>=0.5,<0.13'`: uv 0.13 and 0.14 fail to extract `PyPDF2==1.26.0` (`Invalid tar identity`) while 0.12 does not; rebuild the image to pick the pin up (the base layer hash changes). `_clear_uv_download_cache` now removes uv cache buckets by prefix (`sdists-v11`, `wheels-v8`, `simple-v28`, `builds-v0`, …) instead of the stale `*-v0` names, so the network retry really starts from a clean cache. Tests: `test_bake_venv`.
- **`bake_venv` uv extract → pip fallback** — when `uv pip install` fails with archive extract errors (`Invalid tar` / `Failed to extract`), odpm retries **once** via `python -m pip` (no three uv retries on extract). `ODPM_VENV_INSTALLER=auto|uv|pip` selects the installer (`uv` requires the binary). Local `--find-links` / `UV_FIND_LINKS` remain an accelerator, not a substitute. Docs: `env-dotenv`. Tests: `test_bake_venv`.
- **RPM/DEB declare `typing_extensions`** — host package metadata already required `typing_extensions>=4.0` (`pyproject.toml`); Fedora RPM build failed with `python3dist(typing-extensions) >= 4 is needed`. Spec/`debian/control`/release CI image now install `python3-typing-extensions`; install docs list the full runtime Depends. RPM `%changelog` weekday mismatches that triggered `bogus date` warnings are corrected.
- **Base image ensure: registry presence ∧ stamp (factory bake)** — Kaniko no longer treats a local `.odpm/base_image_identity.json` alone as “exists”. Skip only when the image is present (`crane digest` / docker inspect) and stamp fields match; missing stamp or digest drift → rebuild. Stamp may store `digest`; equality ignores it. Platform fingerprint includes `base_digest`; `ensure_platform` ensures base before skip. `bake_venv` retries install (clears uv cache). Kaniko `ODPM_KANIKO_EXECUTOR_EXTRA_FLAGS` apply in `docker-run` too. Medium Dockerfiles install `uv` with `pip -v` (one expected base rebuild after upgrade). Docs: ADR-016/019/027, `env-dotenv`, `scenarios/ci`. Tests: `test_project_env_modules`, `test_image_layers`, `test_bake_venv`, `test_ci_image_build_backends`.
- **Odoo IDE stubs install for older majors** — pip requirement is `{odooN-stubs|odoo-stubs} @ git+…@X.0` matching each branch’s setuptools `name=` (fixes pip name mismatch and extras-lock `Requirement` parse). Bare `git+` lines are skipped in `managed_distribution_names`. Tests: `test_ide_stubs_requirements`, `test_extras_sync`.
- **Odoo 11 venv bootstrap: `setuptools==57.5.0`** — Python 3.7/3.8 bootstrap no longer pins `setuptools==59.6.0` (58+ removed `use_2to3`), which broke `pip install -r` for Odoo 11 packages such as `feedparser==5.2.1` / `suds-jurko`. Tests: `test_host_config`.
- **Python 3.7 typing inside Odoo 11 containers** — mounted `dev_project` imports `Literal`/`Protocol`/`TypedDict` from `typing` (3.8+). Package init copies them from `typing_extensions` onto `typing` when missing; Debian 11 base image installs `typing_extensions`. Modules on the container import path that use `X | Y` annotations also need `from __future__ import annotations` (otherwise Python 3.7 raises `TypeError` at import — e.g. `postgres_waiter`). Host remains `requires-python >=3.10`. Tests: `test_typing_backports`, `test_py37_container_annotations`.
- **Debian 11 apt via `archive.debian.org`** — after bullseye LTS, live mirrors still publish indexes while many `bullseye-security` `.deb` files 404. Versions in `DEBIAN_APT_ARCHIVE_VERSIONS` (currently `11`) get an injected Dockerfile `RUN` (template `apt_archive_sources_setup.dockerfile`) that rewrites apt sources to the Debian archive and disables `Valid-Until`. Add the next EOL release to that constant deliberately. Docs: ADR-016, ADR-019. Tests: `test_apt_archive`, `test_dockerfile_profiles`.
- **Resilient `apt-get install sudo` in base Dockerfiles** — all `debian_*dockerfile*` install `sudo` with `--fix-missing` and two clean/retry attempts (no `$i` loop: Docker `$$` broke the exit check). Docs: ADR-016, ADR-019. Tests: `test_dockerfile_profiles`.
- **Git dependency mounts after prepare-zone split** — `project.map_folders` again probes the local clone (`build_project` with `skip_materialize`) before adding the volume and `addons_path` entry. After `7b5a0fc1`, fresh links stayed `is_cloned=False`, so already-cloned seed URLs (including `use_oca_dependencies: false`) dropped out of `docker-compose.yml`. Docs: `prepare-zones.md`. Tests: `test_project_env_links`, `test_volume_mapper`.
- **`build_spec_from_config` uses ContainerConfig fields** — fresh venv recreate inside the container no longer reads host `docker_layout` / `project_settings` (AttributeError that broke golden-path compose up). Tests: `test_bake_venv`.
- **`messagebus` group in all base Dockerfiles** — before `apt-get install sudo`, every `debian_*_dockerfile*` ensures `messagebus` exists (`getent`/`groupadd`), so kaniko `direct` does not fail on a host `statoverride` (`unknown system group 'messagebus'`). Docs: ADR-019. Tests: `test_dockerfile_profiles`.
- **`image … ensure` syncs root Dockerfile** — scoped prepare (`IMAGE_ENSURE_STEP_IDS`) now includes `template.dockerfile` and `template.dockerignore`, so layers/kaniko regenerate a stale project-root Dockerfile after `.odpm/` template upgrades. `template.odoo_conf` stays excluded. Docs: ADR-027, `prepare-zones.md`. Tests: `test_cli_image`.
- **Root Dockerfile after `.odpm/` template upgrade** — `template.dockerfile` regenerates the project-root Dockerfile when it no longer matches the rendered `.odpm` template (previously noop when markers still matched and `base_image_identity` matched the stale root — common on a shared PVC after an odpm upgrade). Docs: ADR-007. Tests: `test_project_env_modules`.
- **Noninteractive apt in base Dockerfiles** — all `debian_*_dockerfile*` templates set `DEBIAN_FRONTEND=noninteractive` and `force-confdef`/`force-confold` on `apt-get`, so kaniko `direct` does not hang on a conffile prompt (e.g. host `/etc/sudo.conf`) without a TTY. Docs: ADR-016, ADR-019. Tests: `test_dockerfile_profiles`.
- **Stale worktree registration on a shared volume** — if `worktrees/<tenant>/…` vanished but the bare still lists it (`missing but already registered`), materialize runs `git worktree prune` and retries `worktree add --force` once instead of failing. Docs: ADR-028. Tests: `test_git_worktree`.

### Changed

- **Seed bare from classic; platform build-date before worktree** — with `ODPM_GIT_WORKTREE` / `--git-worktree`, a matching classic clone under `ODOO_PROJECTS_DIR` can seed `mirrors/` without origin traffic; platform `odoo_build_date` resolves in the bare before the first tenant worktree (no tip worktree first). `--no-git-update` still blocks origin but allows disk seed. Same prepare step ids. Docs: ADR-028, `prepare-zones.md`, `project-layout.md`. Tests: `test_git_worktree`.
- **Narrow bare-mirror fetch in worktree mode** — with `ODPM_GIT_WORKTREE` / `--git-worktree`, shared mirrors under `ODOO_PROJECTS_DIR/mirrors/` fetch only the target commit or branch tip at depth 1 (no all-heads / tags sync). History deepen still runs only for `odoo_build_date`. Command flags and worktree SHA resolution are unchanged. Docs: ADR-028, `project-layout.md`. Tests: `test_git_worktree`.

- **Config retire H: AssembledProject replaces public Config** — assembler class renamed to `AssembledProject`; package no longer re-exports `Config`; git/symlink/nested/odoo.conf-docker facades live on `BootstrapHandle` only; CI gate `tests/test_no_public_config.py`. User-facing command behavior is unchanged. Docs: ADR-003, ADR-030, `config-zones.md`.
- **Config retire G: BootstrapHandle without public `.config`** — snapshot is private `_assembled`; `ports_from_assembled` / `host_context_from_assembled` live in `config/assembly.py`; `ports_from_config` and `HostProjectContext.from_config` removed from `host/`; `config.state` no longer imports `host` at runtime. User-facing command behavior is unchanged. Docs: ADR-003, ADR-030, `config-zones.md`.
- **Config retire F: image/git/manifest/capabilities/runtime without bare Config** — image layers, service sources, `DepsLockManager`, manifest host commands, `SystemCheckPolicy.from_bootstrap`, docker capabilities, and Compose runtime backend take the handle / `host_ctx`. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Config retire E: plan/preview and runtime payload without bare Config** — plan preview APIs take `BootstrapHandle` / `host_ctx`; runtime preview cache on the handle (`runtime_preview_cache_config` removed); outside `config/`, runtime JSON write goes through handle accessors. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Config retire D: database low-level APIs take BootstrapHandle** — probe / compose_exec / postgres_admin / adopt helpers / `collect_database_state` / `database pull` accept the handle instead of bare host Config. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.

- **Config retire C: symlinks and compose without bare Config** — SymlinkManager / repo helpers and compose runtime / service builder / generator / document take `host_ctx` or `BootstrapHandle` at public entries (docker capabilities still Config until later). User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Config retire B: BootstrapHandle accessors for git/symlink/workspace** — `project_env` callers use handle wrappers for git-link / symlink / nested compatibility / odoo.conf docker data and workspace fields; public Config methods remain. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Config retire A: project_env tails read via host_ctx** — Templates, BaseImage (+ identity), IDE/debug/analysis paths read listed slices from `env.host_ctx`; `pd_manager` via `env.bootstrap.pd_manager`. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.

### Added

- **Opt-in per-tenant git worktrees** — `ODPM_GIT_WORKTREE=1` or `--git-worktree` materializes remote repos as bare mirrors under `ODOO_PROJECTS_DIR/mirrors/` plus detached worktrees under `worktrees/<tenant>/<repo-key>/` (`tenant` = basename of the odpm project dir). Project symlinks still point at the worktree; `file://` stays classic; `--no-git-update` reuses only when the worktree is already on the expected SHA. Docs: ADR-028, `project-layout.md`, `cli.md`, `env-dotenv.md`, `scenarios/ci.md`. Tests: `test_git_worktree`.
- **Opt-in prune of stale layered CI cache tags** — `ODPM_IMAGE_PRUNE_STALE=1` or `--image-prune-stale` on `odpm image {platform|deps|app|lint} ensure` / `odpm build`. After a successful ensure (hit or miss, including nested parents), deletes other `cache-<layer>-<family>-<ver>-<build_date>-v-*` tags in the same repository, keeping the current fingerprint; floating `mr-*` / publish tags untouched. Remote: `crane ls`/`delete` + best-effort `docker rmi` (fail-soft without crane); local-only: docker. Presence checks remain fail-fast without crane. Docs: ADR-027, `scenarios/ci.md`, `cli.md`. Tests: `test_image_layers`, `test_cli_image`.

### Changed

- **Dependency materializer on BootstrapHandle; Links / VolumeMapper / CI bake read via host_ctx** — `DependencyMaterializer` takes the handle; Links / VolumeMapper / CI bake read paths and settings from `env.host_ctx` (git objects and Config APIs stay on `env.bootstrap.config`); layered CI build uses `host_ctx.arguments`. User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Host database / module-diff APIs take BootstrapHandle; project_env without public `.config`** — status / role / adopt / blocking-drift and `compute_module_diff_for_handle` accept the handle; `detect_database_drift_for_config` removed. Eleven `project_env` services no longer expose `.config` (raw snapshot only via `env.bootstrap.config` inside methods). User-facing command behavior is unchanged. Docs: ADR-003, `config-zones.md`.
- **Pipeline surface without bare Config** — `OdpmPipeline` no longer exposes `.config`; `RuntimeCoordinator` takes `RuntimePorts`, `SystemChecker` takes `BootstrapHandle`, and host `database` / `manifest` / `modules` / `run` commands take `PipelinePorts`. User-facing command behavior is unchanged. Docs: ADR-003, `cli-architecture.md`, `config-zones.md`.
- **Explicit Config slices and runtime state (contributor seam E)** — `CreateProjectEnvironment` now receives `BootstrapHandle`; runtime data lives under `config.runtime`; generated flat slice properties and the runtime facade were removed. `HostProjectContext.from_config` resolves the compose command from runtime plus Docker layout. User-facing command behavior is unchanged. Docs: ADR-030, `config-zones.md`.
- **PrepareContext no longer aliases raw Config (contributor seam C)** — `PrepareContext.config` removed; helpers and database drift resolution use `ports.bootstrap`. Docs: ADR-030, `config-zones.md`.
- **Compose builder / symlinks / service sources take BootstrapHandle (contributor seam D)** — public constructors and materialize APIs accept the handle; drift adds `detect_database_drift_for_handle`. Docs: ADR-030, `config-zones.md`.
- **Runtime IDE / compose preview without raw Config (contributor seam B)** — `prepare/runtime.py` uses `RuntimePorts` IDE helpers; plan clears preview cache via `BootstrapHandle.clear_runtime_config_preview_cache`; compose evaluate uses `ComposePreviewPort.run_with_mutable_snapshot` (no `runtime_cache_config`). Coupling covers `steps_*.py` and `runtime.py`. Commands `odpm prepare` / `plan` / `up` behave the same. Docs: ADR-030, `config-zones.md`.
- **Prepare steps no longer read raw Config (contributor seam)** — `prepare/steps_*.py` for secrets, sources, and compose generate go through `BootstrapHandle` (`secrets_session`) and `PrepareContext` helpers. `tests/test_prepare_config_coupling.py` forbids `bootstrap.config` / `ctx.config` in those step files. Commands `odpm prepare` / `plan` / `up` behave the same. Docs: ADR-030, `config-zones.md`.
- **Config as assembler (contributor contract)** — document Config zones; prefer `HostProjectContext` / ports over growing the flat Config facade. `BootstrapHandle` exposes `env_resolver`, `odoo_conf`, `pd_manager`; `PrepareContext` helpers use the handle (behavior unchanged). Docs: ADR-030, `config-zones.md`. Tests: `test_pipeline_ports`.
- **Explicit runtime engine (Compose)** — stack start lives behind `dev_project/runtime_backend/` (`ComposeRuntimeBackend`); `odpm plan` shows `runtime.ensure_base` then `compose.up` together (absent with `--skip-start`). `start_containers` stays a thin facade; compose argv stays on the Compose adapter. No engine switch yet. Docs: ADR-029, `runtime-backend.md`, `cli.md`. Tests: `test_runtime_backend`, plan/pipeline.
- **Clearer prepare zones in plan/registry** — `git.materialize` split into `git.materialize_developing` → `git.materialize_platform`; dependency clone is `git.materialize_dependencies` (before `project.map_folders`, which no longer clones). `odpm plan` table shows group headers; `image … ensure` still runs scoped prepare then build (documented). Docs: `prepare-zones.md`, ADR-027, `scenarios/ci.md`, `cli.md`. Tests: registry/plan/sources_only contracts.
- **Lint image bakes pre-commit hooks** — `odpm image lint ensure` runs `dev_project.bake_pre_commit` in the lint Dockerfile (isolated `.odpm-lint-bake` git tree + config commit + `safe.directory` + `install-hooks` into the container user cache) so hooks are warm without touching a foreign `.git` under WORKDIR. Re-bake skips commit when nothing is staged. No `pre-commit run --all-files` on application code. Lint fingerprint includes `bake_pre_commit.py`; build needs network. Docs: ADR-027, `scenarios/ci.md`. Tests: `test_bake_pre_commit`, `test_image_layers`.
- **Start command chooses the database** — before Odoo starts, the container takes the database name from `-d` or `--database` on its command (the last one wins) and creates that database when it is missing. `arguments.d` in the mounted `.odpm/runtime/config.json` is only the fallback. The same image can open, test, or update another database without a rebuild. Docs: `cli.md`, `project-layout.md`, `generated-files.md`. Tests: `test_run_odoo`, `test_run_with_pydevd`.
- **Package builds stamp ``odpm --version``** — `scripts/write_build_meta.py` writes `dev_project/build_meta.json` (gitignored; shipped via package-data). Installed deb/rpm/wheel without `.git` print `odpm version: … (sha, YYYY-MM-DD)` like a checkout. RPM injects the file into the `git archive` tarball before `rpmbuild`. Deb/rpm install smoke asserts the stamp. Docs: `packaging.md`, install deb/rpm. Tests: `test_version_info`.

### Fixed

- **CI app image runtime config includes ``options``** — `prepare_ci_build_context` refreshes secrets, reloads the manifest, and runs `generate_odoo_conf_docker_data()` before writing `runtime/config.json`, so `image app ensure` no longer ships an empty `odoo_config_data` (which caused `KeyError: 'options'` in `wait_for_postgres`). Still no `template.odoo_conf` in the image-ensure prepare allowlist. Docs: ADR-027, `scenarios/ci.md`, `odoo-conf.md`. Tests: `test_ci_bake_odoo_config`.
- **Golden-path HTTP ready probe** — readiness uses `/web/health` (200) instead of `/web/login`, so a loaded Odoo with a 403/redirecting login page is not reported as “HTTP down”. `wait_for_http_ok` no longer follows redirects by default (so accepted 303 is meaningful). On timeout the error includes a response-body snippet, `Server` / `Via` / `Content-Type`, and `proxy-env`. The probe ignores `HTTP_PROXY`: Python urllib does not match `127.0.0.1` against `no_proxy=127.0.0.0/8`, so a local proxy (runner `:10809`) was answering 403 before Odoo saw the request. Docs: `ci.md`, ADR-006. Tests: `test_http_wait`, `test_golden_path`.

## [4.8.0-beta] - 2026-11-04

**Pre-release 4.8.0-beta** on branch `4.8.0-dev`; stable line remains **4.7.0** (`LATEST_STABLE_RELEASE`). Layered CI images, explicit CLI verbs, compose suffix/port offset, remote DB pull. No breaking changes for v1 flat `odpm.json`; 4.8 features remain opt-in except the CI image build path (ADR-027).

### Breaking

- **Layered CI images only** — `odpm build` / `odpm image … ensure` build via stages `base → platform → [deps] → app` (lint separate FROM platform). Monolithic final `dockerfile_ci` bake-in-app path is no longer the build path; venv lives in **platform**. Optional **deps** when lock/manifest has `dependencies`. Registry tag families **dev** (`ODPM_BASE_IMAGE_PROFILE=full`) and **runtime** (`medium`); scenario `ci` and base profile `ci` are **not** renamed. Flow: `prepare --stop-after sources` → plan miss → ensure. `odpm image` uses scoped prepare (sources + secrets). Remote presence / publish-tag alias after kaniko need `crane`. ADR-027. Tests: `test_image_layers`, `test_cli_image`. Docs: `cli.md`, `scenarios/ci.md`, CHANGELOG.
- **Nested deps are sources-only** — with `use_oca_dependencies`, nested `odpm.json` no longer inherits `services` / `service_patches` into host compose, and no longer merges nested top-level `requirements_txt` into the host venv. Nested discovery contributes **git URLs** (plus version compatibility checks) only; declare sidecars and pip packages on the **host** `odpm.json` (or plugins). Removed `dev_project/manifest/nested_compose.py` and legacy `resolve_dependency_urls`. Migration: copy needed sidecars/`requirements` into the consuming project. Tests: `test_dependency_resolver`, `test_nested_odpm_integration`, `test_extension_api_d4`. Docs: `plugins.md`, `user-settings.md`, `platform-fork.md`, ADR-004/009.

### Added

- **`odpm image <layer> ensure`** and **`prepare --stop-after sources`** — idempotent CI layers with schema-v1 fingerprints; CI allowlist includes `image`. ADR-027.
- **Explicit CLI verbs** — `odpm up` / `prepare` / `init` / `build`; stack ops `odpm database backup|restore|drop|list` (prepare+compose up); host `database status|ensure-role|pull` unchanged. Global `-V` alongside `--version`. 4.8 compatibility shim maps bare/legacy flags with deprecation warnings; 5.0 will make bare `odpm` print subcommand help. CI allowlist distinguishes host vs stack `database`. ADR-026. Tests: `test_cli_normalize`, `test_system_check_policy`. Docs: `cli.md`, `cli-architecture.md`.
- **Compose suffix + port offset** — optional `ODPM_COMPOSE_SUFFIX` is a full peer of `ODPM_COMPOSE_PREFIX` for physical stack naming (`db-dev`, `acme-odoo-dev`, `-p`); `ODPM_PORT_OFFSET` shifts host publish ports and host-facing core ports (`effective_*`), including debugger under `pydevd_connect`. Fragments on disk stay unoffset; database status shows effective postgres port while snapshot keeps raw. Docs: `env-dotenv.md`, ADR-012/014. Tests: `test_compose_service_names`, `test_compose_ports`, `test_compose_network`.
- **Remote DB pull** — `odpm database pull` downloads a zip from a remote Odoo `/web/database/backup` into `BACKUP_DIR` (master password via env `ODPM_REMOTE_DB_MASTER_PWD` only). Builtin recipe `odpm run pull-remote-db` is a pull+restore **shortcut** only; full pipelines (restore + `-i`/`-u`/`--set-admin-pass`) are composed in shell from the pull primitive. Host HTTP helper in `dev_project/tools/http_download.py`. Intended for developer/server. Docs: `cli.md`, `recipes.md`. Tests: `test_http_download`, `test_database_pull_cli`, `test_recipes`.
- **Remote pull UX** — preflight `/web/database/list` (DB found / missing); logs for auth success and download start; MiB progress heartbeats via logger; recipe `capture` keeps stderr live (stdout-only pipe). Tests: `test_http_download`, `test_database_pull_cli`, `test_recipes`.
- **Dev version line + git build stamp** — development line started as `4.8.0-dev` (`LATEST_STABLE_RELEASE` remains `4.7.0`). `odpm --version` prints `odpm version: … (sha, YYYY-MM-DD)` when sources sit in a git checkout; installed packages without `.git` print the version only. CI/docs workflows and `mkdocs` `edit_uri` target `4.8.0-dev`. Docs: `release-lines.md`, `packaging.md`. Tests: `test_version_info`, `test_release_packaging`.

### Changed

- **Release gate (R8 / 4.8.0-dev)** — `RELEASE_VERSION` → `4.8.0-beta`; `LATEST_STABLE_RELEASE` remains `4.7.0`; deb/rpm pre-release packaging synced; install docs and documentation-versions hub list **4.8.0-beta** in APT/YUM **testing**.
- **Golden-path major from project catalog** — schema/`refresh` match installed `base` to the numeric major of that directory’s `odpm.json` (one catalog per Odoo major); no longer hard-fail unless version is exactly `19.x`. Docs: `demo-projects.md`, `ci.md`, ADR-006. Tests: `test_golden_path`.
- **Golden-path ephemeral `/tmp` wrapper** — CI bootstraps a fresh project under `/tmp` (`bootstrap_golden_path_project.sh`); git clones / images stay in the runner home. Secret `ODPM_GOLDEN_PATH_PROJECT` is optional override; `ODPM_GOLDEN_PATH_MAJOR` selects the demo branch. Job timeout 15 min. Docs: `ci.md`, ADR-006. Tests: `test_ci_docker_workflow`, `test_release_packaging`.

### Fixed

- **`odpm prepare -d`** — prepare accepts `-d` again (parity with legacy `--skip-start -d`) so generated compose bakes the database into the Odoo start command without `compose up`. Golden-path refresh/remedi ate use it to avoid multi-db idle HTTP 403. Docs: `cli.md`, `ci.md`. Tests: `test_cli_normalize`, `test_golden_path`.
- **Golden-path remedi ate ensures app role** — after postgres volume wipe the official image only creates the admin role; remedi ate now runs `odpm database ensure-role` (ready check via `POSTGRES_ADMIN_USER`) before `odpm up -i`, so Odoo no longer fails with `Role "odoo" does not exist`. Docs: `ci.md`. Tests: `test_golden_path`.
- **`database pull` remote-db path safety** — `--remote-db` must be a single path segment (no `/`, `\`, or null bytes); archive path is resolved under `BACKUP_DIR`. Tests: `test_http_download`, `test_database_pull_cli`.
- **Empty git URL → ConfigError** — `normalize_repo_url` / `repo_url_for_link` no longer raise `IndexError` on empty/whitespace URLs; host `odoo_git_link` and `dependencies[i]` are validated at bootstrap. Tests: `test_deps_lock`, `test_host_config`.
- **Missing compose binary during probe** — `FileNotFoundError` for `docker` / `docker-compose` in compose capability probe continues to the next candidate (`ensure` → `None`, `resolve` / `check_docker_compose` → `SystemCheckError`) instead of a traceback. Tests: `test_docker_capabilities`.
- **Install-docs contract + i18n catalog** — install P2 tests assert current `LATEST_STABLE_RELEASE` (4.7.0) and archive layout; ru_RU catalog covers remote DB pull msgids. Tests: `test_install_docs_p2`, `test_ci_i18n`.
- **OCA discovery no longer checkouts developing** — with `use_oca_dependencies`, reading `oca_dependencies.txt` from the developing project no longer calls `checkout_repository` (which switched the tree to `odoo_version`). Branch/commit stay under the developer’s control; checkout still follows `_should_checkout_developing` (explicit `#branch`/`@commit`, or CI/server lock pin). Tests: `test_dependency_materializer`.
- **Bare `odpm` from `$HOME`** — `~/.odpm` (user config home) is no longer treated as a project service directory, so a missing project yields the normal “not an odpm directory” message instead of a `TypeError` in `get_developing_project_link`. Defense-in-depth: missing `--init` / `developing_project` raises `ConfigError`. Tests: `test_phase2_infra`, `test_host_config`.

## [4.7.0] - 2026-09-28

**Stable release 4.7.0** on branch `4.7.0`; supersedes **4.6.0** as `LATEST_STABLE_RELEASE`. Scenario overlays, compose prefix/network, layered `.env`, secrets/Infisical, Odoo 20, CI kaniko, recipes, and related ops tooling. Pre-release **4.7.0-beta** verified packaging and docs channels. No breaking changes for v1 flat `odpm.json`; 4.7 features remain opt-in.

### Changed

- **Release gate (R7 / 4.7.0)** — `RELEASE_VERSION` → `4.7.0`; `LATEST_STABLE_RELEASE` → `4.7.0`; deb/rpm packaging synced; install docs and mike `stable` alias target **4.7.0**.
- **Golden-path local runner** — `scripts/run_golden_path_test.sh` mirrors CI: `refresh_golden_path_project.sh` (`odpm --skip-start`, with git materialize/checkout so platform follows `odoo_version`) and preflight before the HTTP unittest, so a drifted `master` checkout is pinned back to 19.0 and `requirements.txt` changes rebuild the venv; skip refresh with `ODPM_GOLDEN_PATH_SKIP_REFRESH=1`, skip git with `ODPM_GOLDEN_PATH_NO_GIT_UPDATE=1`. Maintenance hint for `ModuleNotFoundError` / branch drift. Docs: `ci.md`.
- **Policy compose (ADR-024)** — scenario→security defaults and conflict rules (`effective_binds`, password bootstrap) live in `policy_compose.PRESETS`; `ScenarioPolicy.from_scenario` remains the public factory; `security_profiles` keeps parsers/binds helpers with lazy forwarders. Tests: `test_policy_compose`. Docs: ADR-024, `security.md`, ADR-023 References.

### Added

- **Local sidecar gates (`user_settings.sidecars`)** — map of logical compose sidecar name → boolean; `false` drops the service from plan fragments, `.odpm/compose/fragments/`, and `docker-compose.yml` (after `service_patches`); missing/`true` keeps it. Strict JSON booleans; `db`/`odoo` forbidden. ADR-025. Tests: `test_sidecar_gates`, compose document/fragments. Docs: `user-settings.md`, `config-split.md`, `plugins.md`.
- **Host recipes (`odpm run`)** — phased host recipes re-exec odpm as subprocesses; YAML linear recipes under `.odpm/recipes/`; builtin `apply-modules-from-diff` for server (diff → conditional `-i`/`-u` → `record-applied`). CI allowlist includes `run`; end-to-end apply via `run` is not supported under `ci`. Tests: `test_recipes`. Docs: `recipes.md`, `deploy-marker.md`, `cli.md`, `server.md`.
- **Modules from git diff + deploy marker** — `odpm modules diff` / `record-applied`; baseline `--diff-base` > `ODPM_DIFF_BASE` > `CI_MERGE_REQUEST_DIFF_BASE_SHA` > `.odpm/deploy/last_applied.json`; formats text/shell/json; CI allowlist includes `modules`. Tests: `test_module_diff`. Docs: `deploy-marker.md`, `cli.md`, `server.md`, `generated-files.md`.
- **CLI module lists for `-i` / `-u`** — optional comma-separated module CSV on `-i`/`-u` overrides `init_modules` / `update_modules` for that run; bare flags still read `user_settings.json`. `--export-po-files` uses settings unless `-u CSV` is given. Empty CLI lists raise `ConfigError`. Tests: `test_host_cli_args`, `test_cli_module_lists`. Docs: `cli.md`, `user-settings.md`, `local-dev-from-scratch.md`.
- **Security profiles (ADR-023)** — `convenience` / `hardened` on `ScenarioPolicy` (`ODPM_SECURITY_PROFILE` / `--security-profile`; defaults from scenario). Hardened bootstraps `odpm.db_manager_password` + `odpm.db_default_admin_password` into `.odpm/secrets.json` when writing new settings refs; deep-expand `${@secret:}` / `${VAR}` across `user_settings.json` (two-phase bootstrap for Infisical); WARNING on raw plaintext password fields (no rewrite). Publish binds for developer/server come from the profile; `ci` keeps scenario-owned binds and never password-bootstraps. Tests: `test_security_profiles`, `test_scenario_policy`. Docs: `security.md`, ADR-023, `cli.md`, scenario pages.
- **Odoo 20.0 support** — `ODOO_LATEST_VERSION` is `20.0`; default env map uses Debian 13, Python 3.14, PostgreSQL 18; debugger/venv bootstrap pins for Python 3.14. Default-manifest creation resolves omitted `python_version` / `distro_*` / `postgres_version` from the version map (including partial developing `odpm.json`). Tests: `test_host_config`. Golden-path CI and public demo examples remain on Odoo 19.0.
- **Python 3.14 gevent override** — Odoo `requirements.txt` still selects `gevent==24.11.1` for `python_version >= 3.13` (no 3.14 pin); that sdist fails on 3.14. odpm rewrites the pin to `gevent==26.9.0` (cp314 wheels) for both the special gevent install and `-r` install. Tests: `test_bake_venv`.
- **Python 3.14 libsass override** — Odoo pins `libsass==0.22.0`; its sdist `setup.py` fails on 3.14 (`ast.Constant` has no `.s`) and there is no manylinux aarch64 wheel (Apple Silicon / arm64 containers hit this first). odpm rewrites to `libsass==0.23.0` on Python ≥3.14; Debian base images keep `build-essential` for arm64 sdist compile. Tests: `test_bake_venv`.
- **PostgreSQL 18+ Docker volume layout** — official `postgres:18+` images mount `/var/lib/postgresql` (PGDATA `…/{major}/docker`); odpm compose, host bind path, `postgres --single -D`, and cluster fingerprints follow that layout while ≤17 keep `/var/lib/postgresql/data`. Tests: `test_postgres_paths`.
- **Base image profile override (4.7.0-beta)** — optional `ODPM_BASE_IMAGE_PROFILE` (`full` / `medium` / `ci`) in process env or layered `.env` overrides the scenario default Dockerfile profile without changing other `ScenarioPolicy` knobs; invalid values fall back with a warning. ADR-007 amendment. Tests: `test_dockerfile_profiles`. Docs: `env-dotenv.md`, `adr-007-base-image-profiles.md`, `developer.md`, `ci.md`, `server.md`, `generated-files.md`.
- **Scenario-aware odoo_conf frozen keys (ADR-022)** — global frozen (`addons_path`, `data_dir`, `admin_passwd`, `http_port`) in every scenario; `db_*` allowed only in effective `ci` (external DB via ordinary `scenarios.ci.odoo_conf.options`, optional `${@secret:}`); derived `ci_manifest_db_override` skips false `template.odoo_conf` regen and `db_host_mismatch` drift. Tests: `test_manifest_odoo_conf`, `test_manifest_scenario_overrides`, `test_odoo_conf_ci_db_override`. Docs: ADR-022, `odoo-conf.md`, `odpm-json.md`, `ci.md`.
- **Secrets providers + Infisical (ADR-021)** — `SecretsProvider` protocol (`file` + Infisical Universal Auth via stdlib REST, no extra pip deps); one fetch per process (`ensure_secrets_source` + session); prepare step `secrets.fetch` before `secrets.materialize`; `secrets.provider` in manifest v2 (overlay replaces the object); CLI `--secrets-provider` and env `ODPM_SECRETS_PROVIDER` / `INFISICAL_*`; CI bake always `ensure`s on the same session. `--plan` + `${@secret:}` may hit the API on setup. Tests: `test_secrets_providers_resolve`, `test_secrets_provider_file`, `test_secrets_provider_infisical`, `test_infisical_client`, `test_secrets_fetch_prepare`. Docs: ADR-021, `secrets.md`, `odpm-json.md`, `env-dotenv.md`, `cli.md`.
- **CI prepare-only policy (4.7+)** — `SystemCheckPolicy` skips Docker daemon / compose CLI probe for `ci` + `kaniko` + `direct` + `--skip-start`/`--build-image`; structural compose validate stays on; bare `odpm` in `ci` rejected unless allowlisted; layered dotenv wired into image-builder resolve; ADR-017. Tests: `test_system_check_policy`, `test_odpm_pipeline`, `test_ci_image_build_backends`. Docs: `ci.md`, `env-dotenv.md`, `tools-by-scenario.md`.
- **Scenario-driven env wizard (4.7+)** — interactive `.env` asks `ODPM_SCENARIO` first; CI branch prompts builder/Kaniko mode (default `direct`)/registry/push without ports; ADR-018. Tests: `test_user_env_ci_wizard`, `test_user_env_debugger`. Docs: `env-dotenv.md`.
- **Kaniko base image build (4.7+)** — base image uses `ImageBuildBackend`; with `kaniko`, base always pushes to `ODPM_BASE_IMAGE_REGISTRY` (fail-fast if unset); final push stays independent; ADR-019. Tests: `test_project_env_modules`, `test_ci_image_build_backends`. Docs: `ci.md`, ADR-016 cross-link.
- **Compose `privileged` / `pid` on sidecars (4.7+)** — whitelist `privileged` (boolean) and `pid` (string, e.g. `host` / `service:<name>`) on manifest `services` / `service_patches` (schema + passthrough + `${VAR}` / `${@service:}` / `${@secret:}` expand in `pid`); structural compose checks. Tests: `test_manifest_v2_reader`, `test_env_substitution`, `test_compose_validate`, `test_compose_fragments`. Docs: `odpm-json.md`, `plugins.md`, ADR-009.
- **CI image build backends (4.7+)** — pluggable `docker` (default) and `kaniko` for `odpm --build-image`; CLI `--image-builder` / `--image-push` and env `ODPM_CI_IMAGE_BUILDER` / `ODPM_CI_IMAGE_PUSH` / Kaniko executor settings; ADR-016. Tests: `test_ci_image_build_backends`. Docs: `ci.md`, `cli.md`, `env-dotenv.md`.
- **Compose `hostname` / `healthcheck` on sidecars (4.7+)** — whitelist `hostname` and Compose-shaped `healthcheck` on manifest `services` / `service_patches` (schema + passthrough + `${VAR}` / `${@service:}` / `${@secret:}` expand in strings); structural compose checks for hostname/healthcheck types. Tests: `test_manifest_v2_reader`, `test_env_substitution`, `test_compose_validate`, `test_compose_fragments`. Docs: `odpm-json.md`, ADR-009.
- **Manifest `odoo_conf` extra INI sections (4.7+)** — `odoo_conf` may declare module sections (`redis_server`, `s3_server`, …) beside `options`; schema + deep merge + `${@secret:}` / `${@service:}` expand. Reserved keys still apply only to `options`. Tests: `test_manifest_odoo_conf`, `test_odoo_conf_builder`. Docs: `odpm-json.md`, `odoo-conf.md`.
- **`${@secret:<key>}` in manifest (4.7+)** — expand values from `.odpm/secrets.json` into `services` / `service_patches` / hooks / `odoo_conf` (dotted keys); requires existing secrets file or `--secrets-file` (import before Config bootstrap); placeholders rejected; intentional duplication into generated compose YAML for sidecars. Tests: `test_env_substitution`, `test_secret_refs`, `test_odpm_pipeline`. Docs: `odpm-json.md`, `secrets.md`, `plugins.md`.
- **`${@service:<name>}` in compose fields (4.7+)** — logical compose service refs (`db`, `odoo`, sidecars) expand to physical names from `ODPM_COMPOSE_PREFIX` / `POSTGRES_SERVICE_NAME` in whitelist `services` / `service_patches` strings (`environment`, `command`, …) and hook argv; ADR-012 amendment. Docs: `docs/reference/odpm-json.md`, `docs/reference/env-dotenv.md`. Tests: `test_env_substitution`, `test_compose_service_prefix`, `test_compose_service_names`.
- **Manifest `service_sources` (4.7+)** — named git links for sidecar/build contexts in manifest v2; prepare step `sources.materialize` clones to `${ODOO_PROJECTS_DIR}/service-sources/<name>`; `${@source:<name>}` substitution and `ODPM_SOURCE_*` env keys; optional `services.*.source` validation; `deps.lock.json` `service_sources` map; not added to `addons_path`. ADR-015. Docs: `docs/reference/service-sources.md`. Tests: `test_service_sources_manifest`, `test_service_sources_materialize`, `test_service_sources_lock`, `test_service_sources_addons_path`, extended `test_env_substitution`.
- **Manifest `secrets.required` (4.7)** — optional `secrets` block in manifest v2 (and scenario overlays) to declare required `.odpm/secrets.json` keys; warnings on `odpm manifest validate` and `odpm plan`; hard stop before compose when `required: true` and secrets are missing or placeholders. Tests: `test_manifest_secrets_policy`.
- **Scenario overlay `hooks` and `dependencies` (4.7)** — per-scenario lifecycle hooks and extra git dependencies in `scenarios.developer` / `server` / `ci`; merge with top-level base (hooks append per phase; dependencies append + dedupe like `requirements`); effective slice wired into `ManifestView.hooks`, flat `dependencies`, and `odpm plan` hook steps. ADR-011 amendment. Tests: `test_manifest_scenario_overrides`, `test_manifest_v2_reader`, `test_manifest_hooks`, `test_scenario_plan_matrix` (A18b).

### Changed

- **PostgreSQL roles: app NOSUPERUSER + admin `postgres`** — compose `POSTGRES_USER=postgres`; `ensure_app_role` always reconciles `postgres` (SUPERUSER) and `odoo` (`LOGIN NOSUPERUSER CREATEDB`), installs `unaccent`/`pg_trgm` on `template1`, and bootstraps both roles in single-user mode when no admin login exists. Shared password via `POSTGRES_ODOO_PASS`. Tests: `test_database_ensure_role`, `test_postgres_admin`. Docs: `database-state.md`, `security.md`.
- **Server scenario binds all published ports to `127.0.0.1`** — Odoo, Gevent, and sidecar ports (not only Postgres). `ScenarioPolicy.bind_published_ports_localhost`. Tests: `test_compose_generator`, `test_scenario_policy`. Docs: `server.md`, `security.md`.
- **Ubuntu Odoo base images dropped** — removed experimental `ubuntu_*_dockerfile` templates and `DISTRO_INFO["ubuntu"]`; `distro_name=ubuntu` (or unknown distro/version) raises `ConfigError`. Host `.deb` install on Ubuntu and GHA `ubuntu-*` runners are unchanged. Docs: `odpm-json.md`, ADR-007.

- **Golden-path refresh accepts baseline DB drift in CI** — `refresh_golden_path_project.sh` / remedi ate pass `--accept-database-drift` for `postgres_major`, `odpm_scenario`, and `data_dir_empty_changed` (no TTY); still not `data_path` / `app_role_missing`. If Postgres stays down after a major bump, wipe volume + remedi ate; fail-fast when `odoo_version` is not `19.x`. Tests: `test_golden_path`. Docs: `docs/contributing/ci.md`.
- **Server scenario uses git clone for platform** — same as `developer`: prepare `git.materialize` clones the platform repo; removed legacy nightly zip download (`PlatformSourcesService`), free-space/Yandex Disk helpers, and `get_platform_sources`. Pin via `odoo_build_date` / `--odoo-build-date`. Docs: `docs/scenarios/server.md`, `docs/operations/non-interactive.md`.
- **Golden-path CI gate ≤9 min** — `release-packages.yml` / `ci-docker.yml` job `timeout-minutes: 9`; refresh uses `ODPM_GOLDEN_PATH_AUTO_REMEDIATE=1` (remedi ate when schema incompatible: `base` 19.x + `web`, and `res_lang.short_time_format` only if mounted Odoo still defines the field); HTTP wait `ODPM_GOLDEN_PATH_TIMEOUT=60`. Install step: `sudo -n` fail-fast + `timeout 60` for `dpkg` (no `-E`: narrow sudoers has no SETENV); narrow NOPASSWD template `scripts/ci/github-actions-runner-sudoers.example`. Docs: `docs/contributing/ci.md`, ADR-006.
- **New projects default `create_demo: false`** in generated `user_settings.json` (`DEFAULT_DB_CREATION_DATA_CREATE_DEMO`).
- **Server scenario compose** — built-in `db` and `odoo` services get `restart: unless-stopped` so stacks survive host reboot (developer/ci unchanged).

### Fixed

- **Checker waits for `-d` database after Postgres recovery** — after verifying credentials on system DB `postgres`, also waits for the CLI `-d` database (retry on recovery / not-yet-accepting); missing target DB is allowed so `ensure_database_exists` can create it. Timeout remains 60s per verify step. Tests: `test_postgres_waiter`, `test_database_checker_wait`. Docs: `database-state.md`.
- **Odoo 20 checker database API** — `OdooDbOps` uses `odoo.modules.db` (`exist` / `create` / `drop` / `list_dbs` / `dump` / `restore`) when major ≥ 20; older majors keep `odoo.service.db`. Empty/`false` `db_country_code` maps to `None` for `create`. Bootstrap calls `parse_config(..., setup_logging=True)` on 20+ to avoid DeprecationWarning. Tests: `test_odoo_db_ops`. Docs: `database-state.md`.
- **Golden-path refresh stale postgres service** — after `odpm` regenerates compose (e.g. legacy `POSTGRES_SERVICE_NAME=db-dev` → default `db`), refresh/remedi ate re-read the physical service name from `docker-compose.yml` before the next `docker compose up`/`exec`, avoiding `no such service: db-dev`. Tests: `test_golden_path`. Docs: `docs/contributing/ci.md`.
- **`${@secret:}` gate is scenario-aware** — bootstrap no longer scans other `scenarios.*` overlays; only the effective slice for active `ODPM_SCENARIO` (aligns with `secrets.required` / `load_manifest`). CI/server without refs in their slice do not need `.odpm/secrets.json` when refs live only under `developer`. Tests: `test_secret_refs`. Docs: `secrets.md`.
- **Kaniko `direct` privilege launch** — `ODPM_KANIKO_EXECUTOR_WRAPPER`, `ODPM_KANIKO_EXECUTOR_EXTRA_FLAGS`, opt-in `ODPM_KANIKO_EXECUTOR_SUDO=1`; preflight when non-root without wrapper/sudo. ADR-016 amended. Tests: `test_ci_image_build_backends`.

## [4.7.0-beta] - 2026-06-23

**Pre-release 4.7.0-beta** on branch `4.7.0-dev`; stable line remains **4.6.0** (`LATEST_STABLE_RELEASE`). Scenario manifest overlays, compose stack prefix, layered host `.env`, and compose stack network. No breaking changes for v1 flat `odpm.json`; 4.7 features remain opt-in.

### Added

- **Scenario manifest overlays (4.7)** — optional `scenarios.developer` / `server` / `ci` blocks in manifest v2 for per-scenario `odoo_conf`, `services`, `service_patches`, and `requirements`; effective slice at load and `odpm manifest validate`; runtime wire into `odoo.conf`, requirements, compose fragments, and plan preview. ADR-011. Tests: `test_manifest_scenario_overrides`, extended `test_manifest_v2_reader`, `test_compose_fragments`, `test_scenario_plan_matrix`.
- **Compose stack prefix from `.env` (4.7)** — optional `ODPM_COMPOSE_PREFIX` for full-stack isolation: physical service keys (`{prefix}db`, `{prefix}odoo`), postgres volume, Docker Compose project name (`-p` / top-level `name:`), automatic rewrite of `depends_on` and manifest sidecars; legacy `POSTGRES_SERVICE_NAME` when prefix unset. Runtime CLI and database drift snapshot include physical names and `compose_project_name`. ADR-012. Tests: `test_compose_service_names`, `test_compose_service_prefix`, `test_compose_runtime`, `test_compose_exec`, `test_database_drift`.
- **Compose stack network from `.env` (4.7)** — optional `ODPM_COMPOSE_NETWORK` / `ODPM_COMPOSE_NETWORK_EXTERNAL` for one named network (managed bridge or external proxy) attached to the full stack; implicit default when unset; prefix rewrite for managed networks; manifest validate warns on `networks: ["stack"]` mismatch. ADR-014. Tests: `test_compose_network`, `test_compose_validate`, extended `test_manifest_scenario_overrides`, `test_user_env_bootstrap`, `test_env_substitution`.

### Changed

- **Layered host `.env` (4.7)** — on read, merge `~/.odpm/.env` (base) with project `.env` (overlay; project wins per key); write target unchanged (`resolve_env_file_path`). Early `ODPM_LOCALE` and manifest `${VAR}` use the effective dict. ADR-013. Tests: `test_user_env_bootstrap`, `test_odpm_locale_env`, `test_env_substitution`.
- **Compose fragment snapshot** — `.odpm/compose/fragments/services.snapshot.json` includes `odpm_scenario`; switching `ODPM_SCENARIO` marks fragments stale for rematerialize.
- **Release gate (R7 / 4.7.0-dev)** — `RELEASE_VERSION` → `4.7.0-beta`; `LATEST_STABLE_RELEASE` remains `4.6.0`; CI/docs workflows target `4.7.0-dev`; deb/rpm pre-release packaging synced; install docs and documentation-versions hub list **4.7.0-beta** in APT/YUM **testing**.

## [4.6.0] - 2026-06-23

**Stable release 4.6.0** on branch `4.6.0-dev`; supersedes **4.5.0** as `LATEST_STABLE_RELEASE`. Debt closure D1–D5 (compose `service_patches`, config hub phase 2, plugin API 1.1, structural compose validation, ops hygiene) plus manifest compose UX and `odoo_conf` overrides. Pre-release **4.6.0-beta** verified packaging, docs channels, and integration gates. No breaking changes for v1 flat `odpm.json`; manifest v2 features remain opt-in.

### Added

- **Manifest v2 compose UX (4.6)** — `${VAR}` expansion in `services` / `service_patches` at manifest load (`expand_env_in_compose_service_map`); `${VAR}` in `hooks` shell argv at execution with merged subprocess env; `user` / `tty` on manifest `composeService` sidecars; docs (`plugins.md`, `odpm-json.md`), ADR-009 update. Tests: `test_env_substitution`, `test_manifest_hooks`, `test_manifest_v2_reader`, `test_compose_fragments`, `test_compose_validate`.
- **Manifest `odoo_conf` overrides (4.6)** — optional `odoo_conf.options` in manifest v1/v2 to override team Odoo settings in git; reserved-key policy blocks odpm-managed keys (`addons_path`, `data_dir`, `db_*`, `admin_passwd`, `http_port`); merge priority disk `odoo.conf` → manifest → odpm-managed; `${VAR}` in `odoo_conf` values; `odpm manifest validate` checks policy. Docs (`odpm-json.md`, `odoo-conf.md`), i18n catalog. Tests: `test_manifest_odoo_conf`, `test_odoo_conf_builder`, `test_manifest_contract`.
- **Unit gate plan/dry-run** — `tests/test_scenario_plan_matrix.py`: documented `odpm plan` and manifest CLI behaviour without Docker daemon (`developer` / `server` / `ci`); traceability table `tests/PLAN_MATRIX.md`; section in `docs/contributing/ci.md`.

### Fixed

- **False positives `--plan-strict` on compose steps** — `plan_strict` and `plan_format` excluded from preview runtime config comparison (`PLAN_ONLY_ARGUMENT_KEYS`): with materialized runtime config, `compose.service` / `compose.generate` are no longer flagged as required changes solely due to `--plan-strict`.

### Changed

- **Release gate (R6 / 4.6.0)** — `RELEASE_VERSION` → `4.6.0`; `LATEST_STABLE_RELEASE` → `4.6.0`; deb/rpm packaging synced; install docs and mike `stable` alias target **4.6.0**.

## [4.6.0-beta] - 2026-06-23

**Pre-release 4.6.0-beta** on branch `4.6.0-dev`; stable line remains **4.5.0** (`LATEST_STABLE_RELEASE`). Debt closure D1–D5: compose `service_patches`, config hub phase 2, plugin API 1.1, structural compose validation and golden snapshots. No breaking changes for v1 flat `odpm.json`; manifest v2 `service_patches` and plugin 1.1 features are opt-in.

### Changed

- **Release gate (R0 / 4.6.0-dev)** — `RELEASE_VERSION` → `4.6.0-beta`; `LATEST_STABLE_RELEASE` remains `4.5.0`; CI/docs workflows target `4.6.0-dev`; deb/rpm pre-release packaging synced.
- **Debt closure (D1)** — post-deploy Pages verify (`verify_pages_deploy.sh` in `docs.yml` and `release-packages`); legacy `services_ru.md` redirect; `architecture-debt` 4.6 track section; roadmap 4.5 plan archived; `i18n.md` branch `4.6.0-dev`.
- **Debt closure (D2)** — ADR-009 compose patch policy; manifest v2 `service_patches` and sidecar `command`/`entrypoint`; `merge_services_with_patches`; plan `compose.patch.*`; reserved `services.odoo` guard; ADR-005 amendment; EN manifest-migration parity.
- **Debt closure (D3)** — Config hub phase 2: narrowed `BootstrapHandle` (`git_repos`, lock manager factory, venv lock hash); `manifest_view` / `repo_odpm_json` on `HostProjectContext`; `ExtensionHostContext.from_host`; `ComposePreviewPort` on `PrepareContext`; coupling guards; ADR-003 amendment.
- **Debt closure (D4)** — Plugin API 1.1 (`EXTENSION_API_VERSION` 1.1, load-time `assert_extension_api_compatible`); optional `compose_service_patches` on compose plugins; nested dependency `services` / `service_patches` inherit (host wins); sample_plugin patch fixture; ADR-004 update.
- **Debt closure (D5)** — Structural compose validation (`compose/validate.py`); `compose.validate` prepare step; golden YAML snapshots per scenario (`developer` / `server` / `ci`); ADR-005 Y3 amendment; `override.yml` merge still deferred.

## [4.5.0] - 2026-06-22

**Stable release 4.5.0** on branch `4.5-dev`; supersedes **4.4.3** as `LATEST_STABLE_RELEASE`. Ships roadmap 4.5 (Config hub slimming, Plugins 2.0, host YAML engine, mandatory integration CI gates, full host gettext coverage, scenario base Dockerfile profiles). Pre-release **4.5.0-beta** verified packaging and docs channels. No breaking changes for v1 flat `odpm.json`; first run after upgrade may rebuild base Docker images (profile suffix + identity fingerprint).

### Changed

- **Release gate (4.5.0)** — `RELEASE_VERSION` → `4.5.0`; `LATEST_STABLE_RELEASE` → `4.5.0`; deb/rpm packaging synced; install docs and mike `stable` alias target **4.5.0**.

## [4.5.0-beta] - 2026-06-22

**Pre-release 4.5.0-beta** on branch `4.5-dev`; stable line remains **4.4.3** (`LATEST_STABLE_RELEASE`). Major roadmap 4.5: Config hub slimming, Plugins 2.0, host YAML engine, mandatory integration CI gates, full host gettext coverage, scenario base Dockerfile profiles. No breaking changes for v1 flat `odpm.json`; first run after upgrade may rebuild base Docker images (profile suffix + identity fingerprint).

### Added

- **Config hub slimming (Phase A)** — C-8 addon layout callers; C-13 plan/runtime via `host_ctx`; C-14 `PipelinePorts` + ADR-003; A4 `user_env` split and `manifest/v1_contract` deprecation warn. Tests: `test_addon_layout_ports`, `test_plan_config_coupling`, `test_pipeline_ports`.
- **Plugins 2.0 (Phase P)** — `EXTENSION_API_VERSION` 1.0, ADR-004; `post_clone` hooks; plan `hooks.*` / `compose.fragment.*` steps; project-local `.odpm/plugins/`; sample plugin contract fixture. Docs: `plugins.md` cookbook.
- **Host YAML engine (Phase Y)** — `dev_project/yaml/`, structured `ComposeGenerator`, fragment merge via ruamel.yaml; ADR-005.
- **Integration CI (Phase I)** — ADR-006 mandatory `http-smoke` on PR; compose-smoke plugin/hooks E2E; weekly golden-path, CI image, deb smoke; compose debug artifacts; `docs/smoke-4.0-checklist.md` §4.5.
- **Host i18n (Phase L)** — `plan_msg()` for `odpm plan`; ~290 host msgids; `check_i18n_catalog.py` CI job; `docs/contributing/i18n.md`, ADR-008.
- **Scenario base Dockerfile profiles (Phase S)** — `ScenarioPolicy.base_image_profile` (`full` / `medium` / `ci`); `debian_12/13_dockerfile_{profile}` templates; `odoo_image_name` profile suffix; `base_image_identity.json` fingerprint (`base_image_profile`, `dockerfile_sha256`); program template sync by sha256. ADR-007; `tests/test_dockerfile_profiles.py`.

### Changed

- **Release gate (4.5.0-beta)** — `RELEASE_VERSION` → `4.5.0-beta`; `LATEST_STABLE_RELEASE` remains `4.4.3`; deb/rpm packaging synced; install docs and documentation-versions hub list **4.5.0-beta** in APT/YUM **testing**.

## [4.4.3] - 2026-06-21

**Stable release 4.4.3** on branch `4.4-dev`; supersedes **4.4.2** as `LATEST_STABLE_RELEASE`. Ships debt remainder from **4.4.3-beta** (C-12 plan boundary, L2 opt-in locks sync, H hygiene). No breaking changes for v1 `odpm.json`.

### Changed

- **Release gate (4.4.3)** — `RELEASE_VERSION` → `4.4.3`; `LATEST_STABLE_RELEASE` → `4.4.3`; deb/rpm packaging synced; install docs and mike `stable` alias target **4.4.3**.

## [4.4.3-beta] - 2026-06-21

**Pre-release 4.4.3-beta** on branch `4.4.3-dev`; stable line remains **4.4.2** (`LATEST_STABLE_RELEASE`). Patch before planned stable **4.4.3**: debt remainder C-12 (plan boundary), L2 (opt-in locks sync), H (hygiene). No breaking changes for v1 `odpm.json`.

### Added

- **Opt-in manifest locks sync** — `--sync-manifest-locks` with `--update-lock` writes `locks.git` in manifest v2 (`developer` scenario) from collected `.odpm/deps.lock.json`; plan warning when sync is omitted. Docs: `deps-lock.md`, `manifest-migration.md`. Tests: `tests/test_manifest_locks_sync.py`.

### Changed

- **Plan boundary (C-12)** — lock plan warnings and compose preview evaluate paths use `HostProjectContext` / `manifest_view` and `PrepareContext` ports instead of direct `Config` reads; contract test `tests/test_plan_config_coupling.py`.

- **Hygiene polish (Phase H)** — `enter_apply_mode` logs lock source (manifest `locks.git` vs deps.lock path); i18n for runtime lock divergence warnings; `test_plan_locks_preview` and `test_plan_config_coupling` in contract suite; smoke checklist and `ci.md` document compose-smoke-mailpit and contract job. `architecture-debt.md` 4.4.3 closure table.

## [4.3.0] - 2026-06-19

**Release line 4.3.0; `odpm.json` manifest format (`odpm_version`) and `odpm --version` remain 4.0.**

### Added

- **Plan/dry-run unit gate** — `tests/test_scenario_plan_matrix.py` covers documented `odpm plan` / manifest CLI behaviour without a Docker daemon (scenarios `developer` / `server` / `ci`); traceability in `tests/PLAN_MATRIX.md`; `docs/contributing/ci.md`.

### Fixed

- **`--plan-strict` false positives on compose steps** — `plan_strict` and `plan_format` are stripped from runtime-config preview comparison (`PLAN_ONLY_ARGUMENT_KEYS`), so `--plan-strict` no longer marks `compose.service` / `compose.generate` as required updates when runtime config is already materialized.

### Changed

- **Unified user-facing version** — `ODPM_VERSION` aliases `RELEASE_VERSION` (`4.4.2`): `odpm --version`, pip/PyPI wheel, deb/rpm, and git tags now show the same value. Manifest contract `odpm_version: "4.0"` unchanged. Docs: `packaging.md`, ADR-001, `odpm-json.md`. Tests: `test_release_packaging.py`, `test_pyproject_packaging.py`.

- **Automatic PyPI on release tags** — `release-packages.yml` job `publish-pypi` uploads wheel/sdist after deb/rpm smoke: stable `v*` tags to production PyPI, pre-release tags to TestPyPI; pip assets attached to GitHub Release. Tag must match `RELEASE_VERSION` (`scripts/verify_release_tag_version.py`). Manual `publish-pypi.yml` kept for ad-hoc uploads.

## [4.4.2] - 2026-06-20

**Patch release 4.4.2 on branch `4.4-dev`; manager `ODPM_VERSION` 4.4; flat v1 `odpm_version` contract remains `4.0`. Manifest v2 is opt-in (`manifest_schema: 2`). Ships debt-closure phases P1–P6 after `4.4.0-beta`; no breaking changes for existing v1 projects.**

### Changed

- **Documentation hygiene (Phase 6)** — `architecture-debt.md` debt tracker P0–P6; `todo.md` backlog triage; `plugins/todo_ru.md` redirect to `plugins.md`; `goals_ru.md` golden-path post-4.4 backlog.

- **Config slimming C-11 (prepare boundary)** — prepare steps read via `host_ctx`, `git_repos`, and `DepsLockManager` helpers instead of `ctx.config`; `SystemCheckPolicy.from_host_context`; plan compose/database previews use host paths where sufficient. Contract: `tests/test_prepare_config_coupling.py`.

- **Release gate (4.4.2)** — `RELEASE_VERSION` → `4.4.2`; deb/rpm packaging synced; debt tracker P1–P6 marked released.

### Added

- **CI / compose smoke (Phase 5)** — `minimal_odpm_fixture` optional manifest v2 + Mailpit; `ComposeSmokeMailpitIntegrationTests` with `ODPM_COMPOSE_SMOKE_MAILPIT=1`; compose-smoke uses `tests/odpm_subprocess.py`; golden-path mandatory criteria in `docs/contributing/ci.md`.

- **Locks UX (Phase 4)** — dual-source docs (v1 deps.lock vs v2 `locks.git`); `odpm plan` warnings for lock source and manifest↔deps.lock drift; warning on `git.lock_verify` when sources diverge.

- **Manifest contracts (Phase 3)** — `odpm manifest validate` (JSON Schema v1/v2 + compat); stricter v2 `services` schema (`image` required); version axes documented in odpm-json.md.

- **CI secrets bake (TD-FEAT-09 Phase B)** — `ODPM_BAKE_SECRETS=1` copies materialized `.odpm/runtime/secrets.json` into CI build context and Dockerfile (`COPY` + `ENV ODPM_SECRETS_PATH`). ADR-002; extended `test_ci_secrets_smoke`; `tests/odpm_subprocess.py` for stable CLI subprocess tests.

## [4.4.0-beta] - 2026-06-19

**Release line 4.4.0-beta on branch `4.4-dev`; manager `ODPM_VERSION` 4.4; flat v1 `odpm_version` contract remains `4.0`. Manifest v2 is opt-in (`manifest_schema: 2`). Roadmap 4.4 epics complete; no breaking changes for existing v1 projects.**

### Changed

- **Release gate (4.4.0-beta)** — `RELEASE_VERSION` → `4.4.0-beta`; deb/rpm packaging synced; ruff lint baseline fixes (unused imports, complexity noqa on container config validator).

## [4.4.0-alpha] - 2026-06-19

**Release line 4.4.0-alpha on branch `4.4-dev`; manager `ODPM_VERSION` 4.4; flat v1 `odpm_version` contract remains `4.0`. Manifest v2 is opt-in (`manifest_schema: 2`). Breaking changes for existing v1 projects: none.**

### Added

- **4.4 release docs and CI contract (4.4)** — [docs/reference/manifest-migration.md](docs/reference/manifest-migration.md); v2 fields in [odpm-json.md](docs/reference/odpm-json.md); CI job `contract` (`tests.test_manifest_contract`) and branch `4.4-dev` in workflows; `architecture-debt.md` 4.4 section; [goals_ru.md](goals_ru.md) plugin API marked done.

- **Extension registry foundation (4.4)** — package `dev_project/extensions/`: frozen `ExtensionHostContext`, prepare-step plugin protocols, pluggy hook `odpm_prepare_steps` with entry-point group `odpm.prepare_steps`, `register_prepare_step` / `register_compose_fragment`. `prepare.get_prepare_steps()` merges built-in steps with extensions sorted by `order`. Tests: `tests/test_extension_entry_points.py`.

- **Manifest lifecycle hooks (4.4)** — `hooks.post_prepare` / `hooks.pre_up` in manifest v2 (shell argv and pluggy plugin ids). `run_lifecycle_hooks` after prepare and before `docker compose up`. Entry-point group `odpm.hooks`. Reference Mailpit service spec and [docs/reference/plugins.md](docs/reference/plugins.md). Tests: `tests/test_manifest_hooks.py`.

- **Compose service fragments (4.4)** — `dev_project/compose/fragments.py` merges manifest v2 `services` with `register_compose_fragment` plugins; YAML render without PyYAML. Prepare step `compose.fragments` materializes `.odpm/compose/fragments/*.yml`; `{COMPOSE_SERVICE_FRAGMENTS}` placeholder in docker-compose template; `ComposeGenerator` injects extra services. Tests: `tests/test_compose_fragments.py`.

- **Manifest migrate and locks sync (4.4)** — `odpm manifest migrate [--write]` transforms flat v1 `odpm.json` to nested manifest v2 (platform/distro/requirements, optional `database` from `user_settings`, `locks.git` from `.odpm/deps.lock.json`). `DepsLockManager` reads `locks.git` when `manifest_schema: 2` (`LockSource.MANIFEST`), otherwise `.odpm/deps.lock.json`. Tests: `tests/test_manifest_migrate.py`, `tests/test_manifest_locks_sync.py`, `tests/test_manifest_cli.py`.

- **Manifest database identity (4.4)** — optional `database.language` / `database.country` in `odpm.json` (v1 flat and v2 nested). Bootstrap merges manifest values over `user_settings.json` `db_creation_data` for new DB creation; new projects get `database` block in default manifest. `create_demo` and admin credentials stay in `user_settings`. Tests: `tests/test_manifest_database_merge.py`.

- **Manifest v2 core (4.4)** — JSON Schema files `odpm_manifest.v1.json` / `v2.json`, `dev_project/manifest/schema.py` and `reader.py` (dual-read v1 flat | v2 nested → normalized flat `ManifestView`). Bootstrap loads via `OdpmJsonReader` → env expand on flat projection; v2 `hooks` / `services` / `locks` on `BootstrapState.manifest_view`. Tests: `tests/test_manifest_v2_reader.py`.

- **Config hub C-8…C-10 (4.4)** — `AddonLayoutState` for addon catalogs and developing subprojects; prepare steps read project paths and policy via `HostProjectContext`; `ConfigPaths.apply_docker_layout()` writes to `docker_layout` slice. Property shims on `Config` preserved.

- **ADR-001 and manifest version model (4.4)** — [docs/contributing/adr-001-extensions-and-manifest-v2.md](docs/contributing/adr-001-extensions-and-manifest-v2.md): separate axes `ODPM_VERSION` (manager `4.4`), `RELEASE_VERSION` (`4.4.0-alpha`), `manifest_schema` / `requires_odpm` (v2), legacy flat `odpm_version` contract line (`4.0`). Package `dev_project/manifest/compat.py` replaces float `odpm_version` vs manager check; v1 `odpm_version: "4.0"` works on manager 4.4. Runtime deps: `jsonschema`, `pluggy`. Tests: `tests/test_manifest_compat.py`. Docs: [packaging.md](docs/contributing/packaging.md).

- **Database state v1** — `.odpm/database/last_run.json` fingerprints PostgreSQL cluster configuration (compose service, data path, `odoo.conf` db settings, application role). Package `dev_project/database/`: drift detection, `odpm database status` / `odpm database ensure-role`, interactive drift resolution with `--accept-database-drift=KIND`, prepare step `database.drift` in `odpm plan`, legacy **adoption baseline** on first run, `postgres_admin` recovery for clusters without login roles. Checker verifies PostgreSQL credentials and records `last_run` from the container; mount `.odpm/database` into the odoo service. Docs: `docs/reference/database-state.md`, updates to `cli.md`, `legacy-project.md`, `non-interactive.md`, `generated-files.md`, `project-layout.md`, `odoo-conf.md`, smoke checklist.

### Fixed

- **`--db-drop` on legacy clusters** — when an Odoo database exists but is owned by another PostgreSQL role, Odoo `exp_drop` skipped silently; checker now falls back to direct `DROP DATABASE` and raises `PostgresError` if the database remains.

## [4.3-rc1] - 2026-06-08

**Release line 4.3-rc1; `odpm.json` manifest format (`odpm_version`) and `odpm --version` remain 4.0.**

### Added

- **VS Code `extraPaths` from Odoo addon graph** — `PythonAnalysisPathsBuilder` fills `python.analysis.extraPaths` / `python.autoComplete.extraPaths` in generated `.vscode/settings.json` from platform, developing project, dependency repos, subproject roots, and venv site-packages; prefers workspace-relative symlink paths. Tests: `test_vscode_python_paths.py`. Docs: `vscode-debug.md`, `generated-files.md`.
- **Auto-install `odoo-stubs` in developer scenario** — `normalize_odoo_stubs_requirements()` pins [odoo-ide/odoo-stubs](https://github.com/odoo-ide/odoo-stubs) git ref by Odoo major (≤ 18); skipped for Odoo ≥ 19 (built-in typing). Stripped on server/ci like debugger packages. Tests: `test_ide_stubs_requirements.py`, `test_scenario_policy.py`. Docs: `vscode-debug.md`.
- **Manifest `${VAR}` substitution (MVP)** — `${VAR}` / `${VAR:-default}` and `$$` escape in whitelist manifest fields: host `odpm.json` (`dependencies`, `odoo_git_link`), host `user_settings.developing_project`, nested dependency `odpm.json`. `EnvResolver` merges process `os.environ` over project `.env`; expand runs immediately after `json.load`. Missing var → localized `ConfigError`. `deps.lock.json` stores resolved URLs/paths (integration tests in `test_env_substitution_lock_integration.py`). Docs: `odpm-json.md`, `user-settings.md`, `git-links.md`, `env-dotenv.md`, `config-hierarchy.md`, `deps-lock.md`, `non-interactive.md`, `team-coordinator.md`. i18n msgid for missing-var error.
- **Architecture debt plan restored as completed status doc** — `docs/contributing/architecture-debt.md` (G/C/E retrospective); `todo.md` synced (deb/rpm, TD-FEAT-09 MVP). Local Cursor rule updated (`.cursor/` gitignored).
- **CI secrets import smoke (TD-FEAT-09 MVP)** — `tests/test_ci_secrets_smoke.py` covers `--secrets-file` → materialize → compose mount for developer; prepare step `skip` in `ci`. Job step in `ci-docker.yml`. Docs: `docs/operations/secrets.md` (GitHub Actions example).
- **PyPI packaging metadata and manual publish workflow** — `pyproject.toml` project metadata (`packaging` runtime dep, GPL-3.0-or-later, URLs, classifiers); [`.github/workflows/publish-pypi.yml`](.github/workflows/publish-pypi.yml) gated `workflow_dispatch` (TestPyPI by default). `tests/test_pyproject_packaging.py` validates metadata and wheel build. Docs: `docs/contributing/packaging.md`.
- **Pluggable debugger backends (stage 2) — `pydevd_connect` / PyCharm Debug Server** — `PydevdConnectBackend`: container connects to IDE via `pydevd-pycharm` (`run_with_pydevd`, in-process `runpy` after `settrace`). Compose `DEV_EXTRA_HOSTS` (`host.docker.internal:host-gateway`) for `pydevd_connect`; no debugger port publish. `PycharmConfigurator` → `.run/Odoo Debug Server.run.xml` (`PyRemoteDebugConfigurationType`); wizard prompts `connect_host` / `suspend` for `pydevd_connect`; plan preview `pycharm.settings` by backend. Tests: `test_run_with_pydevd.py`, compose/profile/pycharm/user_env extensions. Docs: `vscode-debug.md` (both backends, troubleshooting, manual checklist), `env-dotenv.md`, `generated-files.md`. **Note:** end-to-end PyCharm Pro smoke not recorded in CI.
- **Pluggable debugger backends (stage 1)** — `dev_project/debugger/`: registry with `debugpy_listen`, `resolve_debugger_backend()`, `normalize_debugger_requirements()`. `.env`: `ODPM_DEBUGGER_BACKEND`, `ODPM_IDE`, `ODPM_DEBUGGER_CONNECT_HOST`, `ODPM_DEBUGGER_SUSPEND` (interactive wizard for backend/IDE in `developer`). `ContainerConfig.debugger` optional object; `run_odoo.build_odoo_exec_argv` uses backend registry. `debug-profile.json` schema v2 (`backend`, `direction`) with v1 upgrade. `PycharmConfigurator` → `.run/Odoo Remote Attach.run.xml` (Attach to DAP); `RuntimeCoordinator.configure_ide()`; plan step `pycharm.settings`. Tests: `test_debugger_backends.py`, `test_pycharm_configurator.py`, `test_user_env_debugger.py`. Docs: `docs/operations/vscode-debug.md`, `docs/reference/generated-files.md`.
- **Local secrets mount (`developer` / `server`)** — `.odpm/secrets.json` (source, gitignored) materialize → `.odpm/runtime/secrets.json` → read-only mount `/run/odpm/secrets.json` (`ODPM_SECRETS_PATH`). Schema v1 (`schema_version`, flat `secrets` dict). CLI `--secrets-file` imports external JSON at init or on any run; `secrets.example.json` template on project init. Plan step `secrets.materialize`; plan diff shows key count only (no values). `dev_project/project_env/secrets.py`, compose volume + env line. Docs: `docs/operations/secrets.md`. **Follow-up:** TD-FEAT-09 server SOPS / CI env injection.
- **IDE-neutral `DebuggerProfile` v1 (`profile_only`)** — `dev_project/project_env/debug_profile.py`: `DebuggerProfile`, `DebuggerProfileBuilder`, `write_debug_profile()` → `.odpm/runtime/debug-profile.json` (`schema_version: 1`, `debugger`, `path_mappings` with `local`/`remote`). Written when `ScenarioPolicy.include_debugpy` (`RuntimeCoordinator.write_debug_profile` before VS Code). `VscodeConfigurator` delegates path mappings and `launch.json` attach settings to the profile; symlink aliases use `realpath` normalization (macOS `/var` vs `/private/var`). Plan: runtime step `ide.debug_profile`, preview/diff in `plan/debug_profile_preview.py`; `ODPM_DEBUG_PROFILE_REL_PATH` in `constants/ci.py`. Tests: `test_debug_profile.py`, slimmed `test_vscode_debugger_mappings.py`, `test_plan_debug_profile_preview.py`, `tests/debug_profile_test_helpers.py`. Docs: `docs/operations/vscode-debug.md`, `docs/reference/generated-files.md`.

### Changed

- **`BootstrapState` (A4-2 C-7)** — bootstrap-only fields (`developing_project` link, platform link, manifest paths, raw JSON, load flags) moved to `BootstrapState` on `config.bootstrap`; `Config` keeps property shims for backward compatibility. `developing_project` removed from user slice facade (string remains on `UserSettingsState`). `bootstrap_phases` use `config.bootstrap` internally. Tests: `ConfigBootstrapStateTests` in `test_host_config`.
- **`--init --branch` syncs developing repo before reading `odpm.json`** — when the developing clone already contains `odpm.json` (e.g. default branch), `materialize_for_odpm_json` now runs checkout + project symlinks if `--branch` is set instead of skipping git update. Fixes version mismatch and missing developing symlink on re-init. Tests: `test_developing_repo_materializer.py`.
- **`ScenarioPolicy.skip_ide_config`** — renamed from `skip_vscode`; gates VS Code and PyCharm configurators (CI skips all IDE files). `skip_vscode` remains a read-only alias on the policy object.
- **`release-packages` branch artifacts** — workflow runs on push to `4.0-beta` / `4.0-rc1` / `main` (not only tag `v*` / `workflow_dispatch`); uploads combined Actions artifact `release-packages` (`.deb`, `.rpm`, `SHA256SUMS`). GitHub Release assets remain tag-only. README EN+RU CI matrix.
- **`VscodeConfigurator` symlink `pathMappings`** — `launch.json` now adds debugger aliases for project-root and `dependencies/` symlinks (same `remoteRoot` as the mounted real path). Fixes grey breakpoints when opening modules via `project/...` in the odpm tree instead of `~/odoo_projects/...`. `tests/test_vscode_debugger_mappings.py`.
- **`.env` wizard: no SSH key prompt** — first-run wizard no longer asks for `PATH_TO_SSH_KEY`; created `.env` keeps it empty so git uses normal OpenSSH/ssh-agent. Key remains an optional advanced override in `.env` / process env. README EN+RU updated.
- **`ODPM_LOCALE` in `.env` (A1c / L-track)** — optional host CLI locale in project `.env` or `~/.odpm/.env`; empty key follows system/`LANG`. `resolve_effective_locale()` + early bootstrap from project `.env` before cli guards; interactive `.env` wizard prompts for locale; `tests/test_odpm_locale_env.py`. README EN+RU document priority table. Not the same as `db_lang` (Odoo DB language).
- **Lazy `CiImageBuildService` import on host** — `project_env.services` loads `CiImageBuildService` (and `bake_venv`) only for `--build-image`; normal `odpm` / `--init` no longer import `bake_venv` at startup. Subprocess import test in `test_protocols_and_imports`.
- **`check_system` default `true`** — new `odpm init` projects and manifests without an explicit key run beginner git/docker checks and `ensure_base_image` on first start (fixes missing base image build when the key was omitted). CI minimal fixture keeps `"check_system": false` explicitly. README EN+RU document the default.
- **RPM package (B2)** — `packaging/odpm.spec` (pyproject `%pyproject_*` macros on Fedora 41+), `packaging/rpmlint.toml`, `scripts/build_rpm.sh`, `scripts/smoke_rpm_install.sh`; [`.github/workflows/release-packages.yml`](.github/workflows/release-packages.yml) adds **rpm** job + **publish** (`.deb` + `.rpm` + `SHA256SUMS`). README EN+RU: Fedora install path.
- **Debian package (B1)** — `debian/` skeleton (`control`, `rules`, `changelog`, `copyright`); `scripts/build_deb.sh`, `scripts/smoke_deb_install.sh`; [`.github/workflows/release-packages.yml`](.github/workflows/release-packages.yml) builds `odpm_*_all.deb` on tag + `workflow_dispatch`, lintian + install smoke on Ubuntu 24.04, GitHub Release assets + `SHA256SUMS`. README EN+RU: **recommended install** = `.deb` from Releases. `bake_venv` / `check_virtualenv` use `packaging` (not `pip._vendor`); deb **Depends** on `python3-packaging`.
- **Lint CI (A2)** — **ruff** gate on `dev_project/`, `tests/`, `odpm.py`: `[tool.ruff]` in `pyproject.toml`, `scripts/lint.sh`, `.pre-commit-config.yaml` (optional), blocking **`lint`** job in `.github/workflows/ci.yml`. Baseline fixes: unused imports, `TYPE_CHECKING` for `HostProjectContext`, `raise ... from err`, `FrozenInstanceError` in tests. README EN+RU document local lint and pre-commit.
- **`dev_project/host_summaries.py` (A1b)** — localized host human summaries for prepare/compose bootstrap (`log_prepare_*`, `log_starting_containers`, compose fail hint); container raw logs unchanged (English). Catalog + `tests/test_human_summaries.py`; README EN+RU three-layer i18n table.
- **`dev_project/translations.py` (A1)** — host CLI wired to GNU gettext (`_()`, `set_locale()` reads `LC_ALL` / `LANG`); inline `translations` dict removed. Russian catalog `dev_project/i18n/ru_RU/LC_MESSAGES/main.{po,mo}`; `package-data` ships `.mo`. `scripts/sync_i18n_catalog.py` regenerates catalogs; `scripts/check_i18n_catalog.py` verifies code msgids vs ru_RU table; README EN+RU document `xgettext` / `msgmerge` / `msgfmt`. `tests/test_translations.py` covers `ru_RU` locale. Audit follow-up: track `*.mo` in git, reset locale in tests, remove one-shot migration scripts, drop stale `en_US` stub, remove dead `translations` imports.
- **`dev_project/git/runner.py`** — `GitRunner` extracts git subprocess command building and `run_checked` invocation from `GitOperations`; `GitOperations` delegates via thin `_build_git_cmd` / `_run_git` wrappers. Unit tests cover SSH argv, default cwd, and explicit cwd.
- **`dev_project/git/clone.py`** — `RepoCloneService` extracts clone lifecycle (`check_project`, `force_clone_repo`, `clone_repo`, `check_repo_url`) from `GitOperations`; `GitOperations` delegates via thin wrappers. Isolated unit tests cover URL normalization, clone cwd, platform shallow clone, and `check_project` without `chdir`.
- **`dev_project/git/checkout.py`** — `CheckoutService` extracts checkout orchestration (`checkout*`, `switch_to_branch`, low-level `_git_*`) from `GitOperations`; `GitOperations` delegates via thin wrappers. `apply_build_date` uses `CheckoutService.ensure_branch_exists`. Isolated unit tests cover pull-skip on pinned commit, hard `switch_to_branch`, `checkout_repository` sync flags, and explicit-commit fetch.
- **`dev_project/git/build_date.py`** — `BuildDateResolver` extracts odoo build-date resolution (`resolve_head_sha`, `resolve_commit_by_build_date`, `fetch_history_for_build_date`, `resolve_commit_with_fetch`, `apply_build_date`) from `GitOperations`; `GitOperations` delegates via thin wrappers. `apply_build_date` uses `CheckoutService.ensure_branch_exists`; `resolve_commit_with_fetch` keeps the `link._fetch_history_for_build_date` callback. `BuildDateResolverTests` added; `test_git_build_date` scenarios unchanged.
- **`dev_project/git/link.py`** — `HandleOdooProjectLink` composes `GitRunner`, `RepoCloneService`, `CheckoutService`, and `BuildDateResolver` via `_wire_git_services()`; **`dev_project/git/operations.py` removed**. Public link API unchanged; partial-link test helpers call `_wire_git_services()`. `HandleOdooProjectLinkGitServicesTests` replace `GitOperationsTests`.
- **`dev_project/config/manifests/`** — `UserSettingsReader` and `OdpmJsonReader` extract manifest path setup and JSON load from the former `ConfigLoader` facade; `odpm_json_writer.rewrite_odpm_json` writes default manifests. `OdpmJsonReaderTests`, `UserSettingsReaderTests`, and `OdpmJsonWriterTests` in `test_host_config`.
- **`dev_project/config/defaults/factory.py`** — `ConfigDefaultsFactory` extracts `get_developing_project_link`, `create_default_user_setting_json_content`, and `create_default_odpm_json_content` (including interactive Odoo version prompt); wired via `ConfigBootstrapContext.defaults` and manifest reader callbacks. `ConfigDefaultsFactoryTests` in `test_host_config`; `test_noninteractive_init` patches `defaults.factory`.
- **`dev_project/config/artifacts/deprecated.py`** — `DeprecatedConfigHandler` extracts legacy `config.json` migration and deprecated template placeholder scanning; wired via `ConfigBootstrapContext.deprecated` in bootstrap and layout. `DeprecatedConfigHandlerTests` in `test_host_config`; `test_template_upgrade` unchanged.
- **`dev_project/config/transforms/`** — `beautify_module_list` and `OdooBuildDateResolver` extract module-list normalization and build-date resolution; bootstrap wires transforms via `ConfigBootstrapContext.build_date` and direct `beautify_module_list` import. `ConfigTransformsTests` in `test_host_config`.
- **`dev_project/config/bootstrap_context.py`** — `ConfigBootstrapContext` replaces `ConfigLoader` as composition root for manifests, artifacts, defaults, and transforms; bootstrap and layout call context services directly; public `rewrite_odpm_json()` delegates to `odpm_json_writer`. **`dev_project/config/loader.py` removed**. `ConfigBootstrapContextWiringTests`, `BindDevelopingLinkTests`, `BindPlatformLinkTests`; bootstrap slice tests assert context service calls; `config._loader` mocks removed from tests.
- **`dev_project/config/bootstrap_context.py` (C-6)** — `ConfigPaths`, `OdooConfBuilder`, and `GitRepoCoordinator` wired in `ConfigBootstrapContext`; `init_context` aliases `config._paths` / `_odoo_conf` / `_git_repos` from context; `layout` uses `ctx.paths` and `ctx.odoo_conf`; `GitRepoCoordinator` receives injected `paths` and `bind_platform_link` callback. `ConfigBootstrapContextWiringTests` host-services test; `config._git_repos` mocks removed from `test_git_repos`.
- **`dev_project/project_env/services/platform_sources.py`** — `PlatformSourcesService` extracts `download_odoo_nightly_build` from `CreateProjectEnvironment`; `SystemChecker.check_file_system` wires nightly download for server scenario. Developer platform git clone runs in prepare `git.materialize` via `materialize_git_repos`. `PlatformSourcesServiceTests` in `test_project_env_links`.
- **`dev_project/project_env/services/platform_sources.py` (R-1)** — removed unused `download_odoo_repository` (hardcoded `ODOO_GIT_LINK` clone with no production callers); use `get_platform_sources` or `download_odoo_nightly_build`.
- **`dev_project/project_env/services/vscode_configurator.py`** — `VscodeConfigurator` extracts VS Code boundary (`get_vscode_dir_path`, `build_debugger_path_mappings`, `update_vscode_debugger_launcher`, `generate_vscode_settings_json`) from `ProjectTemplates`; `RuntimeCoordinator.configure_vscode` calls the service directly. `VscodeDebuggerMappingsTests` target the service.
- **`dev_project/project_env/services/ci_image_build.py`** — `CiImageBuildService` extracts CI image build orchestration over `CiImageBuilder`; `RuntimeCoordinator.handle_build_image` calls the service directly. `CiImageBuildServiceTests` in `test_project_env_modules`; pipeline tests patch `CiImageBuildService`.
- **`dev_project/project_env/services/docker_base_image.py`** — `BaseImageService` extracts base image orchestration over `BaseImageBuilder`; `SystemChecker.check_docker` and `CiImageBuilder.build_ci_image` call the service directly. `BaseImageServiceTests` in `test_project_env_modules`; `test_phase2_infra` patches `BaseImageService`.
- **`dev_project/project_env/environment.py` (E-5)** — `CreateProjectEnvironment` slimmed to prepare wiring only (`templates`, `compose_generator`, `links`, `mapped_folders`, system-checker attachment); runtime delegates removed. Post-prepare runtime lives in `RuntimeCoordinator` and `project_env.services`.
- **`dev_project/runtime_coordinator.py` (E-6)** — `RuntimeCoordinator` owns post-prepare runtime (CI build, VS Code, compose up) via `run_after_prepare`; `OdpmPipeline` delegates through thin wrappers. `RuntimeCoordinatorPolicyTests` and `RuntimeCoordinatorComposeTests` in `test_odpm_pipeline`; pipeline orchestration under 150 LOC.
- **P2 cleanup** — `RuntimeProjectServicesProtocol` removed; bootstrap phase functions moved to `config/bootstrap_phases.py` (`bootstrap.py` <100 LOC); server nightly download via `PlatformSourcesService`; CHANGELOG E-1…E-4 bullets corrected.
- **`dev_project/check_system.py` (R-2)** — developer platform clone is owned by prepare `git.materialize` (`materialize_git_repos`); init `check_file_system` only validates and logs when the platform repo is not ready yet. `test_phase2_infra` and `test_prepare_context` updated.
- **`dev_project/check_system.py` (R-3)** — server scenario platform nightly download uses `stdin_is_interactive` / `prompt_input`; non-interactive runs fail fast with `NON_INTERACTIVE_SERVER_PLATFORM_MISSING` instead of blocking on `input()`. README EN+RU server/non-interactive sections updated.
- **CI policy (R-4)** — README EN+RU **CI matrix**: `compose-smoke` (minimal fixture [`tests/fixtures/minimal_odpm_project/`](tests/fixtures/minimal_odpm_project/)) is the PR merge gate; full `golden-path` is opt-in (nightly, `workflow_dispatch`, PR label `run-docker`, secret `ODPM_GOLDEN_PATH_PROJECT`). Maintainer comments in `.github/workflows/ci-docker.yml`; `goals_ru.md` #5 updated; `docs/smoke-4.0-checklist.md` and post-audit plan baseline synced. Documented test count **634** passed.
- **`dev_project/host/cli/` (R-5)** — split monolithic `parse_args.py` into focused modules (`args_common`, `args_init`, `args_db`, `args_plan`, `args_compose`, `args_scaffold`); `parse_args.py` is a thin facade (`build_arg_parser`, `parse_args`, `parse_cli_args`). No CLI behavior change; `--help` flag order preserved via explicit registration order in `args_common`.

---

## [4.1.0] - 2026-06-06

Minor release that completes the package layout started in 4.0: **root import shims are removed**. Use canonical paths under `dev_project.prepare`, `dev_project.plan`, `dev_project.compose`, and `dev_project.host`.

### Breaking Changes

- **Removed root import shims.** The following modules no longer exist; import from the canonical package paths instead (see Migration Guide 4.0→4.1 below and README **Migration 4.0→4.1 imports**):
  - `dev_project.prepare_registry` → `dev_project.prepare`
  - `dev_project.plan_compose_preview`, `plan_runtime_preview`, `plan_compose_runtime`, `plan_diff`, `plan_format`, `plan_cli` → `dev_project.plan.*`
  - `dev_project.compose_service_builder`, `compose_runtime`, `compose_command_render`, `start_command` → `dev_project.compose.*`
  - `dev_project.host_context`, `host_runtime`, `host_user_env`, `host_cli/*` → `dev_project.host.*` / `dev_project.host.cli.*`
  - `dev_project.project_env.compose` → `dev_project.compose.ComposeGenerator` (from `dev_project.compose.generator`)
  - `dev_project.inside_docker_app.cli_params`, `inside_docker_app.parse_args` → container checker uses `inside_docker_app.params`; host CLI uses `dev_project.host.cli.*`
- **`DeprecationWarning` on shim import is gone** — shims no longer exist; stale imports fail with `ModuleNotFoundError`.

### Changed

- **Production and tests use canonical imports only.** `CreateProjectEnvironment` imports `ComposeGenerator` from `compose.generator`; compose template upgrade uses `project_dir_manager.template_needs_upgrade`.
- **Container checker CLI flag names** live in `dev_project.inside_docker_app.params` (no host-package dependency).
- **590 tests** in `unittest discover` (7 skipped opt-in Docker integration tests); shim deprecation and duplicate shim smoke tests removed.

### Migration Guide (4.0 → 4.1)

If you already migrated imports when 4.0 shims emitted `DeprecationWarning`, **no further action is required**.

1. **Replace any remaining root shim imports** in custom scripts, CI, or forked modules. Use the mapping table in README **Migration 4.0→4.1 imports** (same paths as the 4.0 deprecation messages).
2. **Typical replacements:**
   ```python
   # Before (4.0 shim — removed in 4.1)
   from dev_project.prepare_registry import make_prepare_context
   from dev_project.host_cli.args import OdpmCliArgs
   from dev_project.project_env.compose import ComposeGenerator

   # After (4.1 canonical)
   from dev_project.prepare import make_prepare_context
   from dev_project.host.cli.args import OdpmCliArgs
   from dev_project.compose.generator import ComposeGenerator
   ```
3. **Re-run your extension tests** after updating imports; `@patch` targets must use canonical module paths (e.g. `dev_project.compose.generator.template_needs_upgrade`, not `dev_project.project_env.compose.*`).

See also [CHANGELOG-RU.MD](CHANGELOG-RU.MD) for the Russian version.

---

## [4.0.0] - 2026-06-06

Version 4.0 is a major architectural release. The user-facing goal is unchanged: prepare a reproducible Odoo development environment from `odpm.json`. The implementation was rebuilt around a host pipeline, typed container configuration, three usage scenarios, reproducible git dependency locking, and an installable Python package.

### Breaking Changes

- **Removed legacy host modules and import paths.** Deleted: `host_config.py`, `host_project_env.py`, `handle_odoo_project_git_link.py`, `host_start_string_builder.py`, `inside_docker_app/main.py`. Use `dev_project.config`, `dev_project.git`, and `dev_project.project_env` instead.
- **Container configuration is file-based only.** Compose mounts `.odpm/runtime/config.json` and sets `ODPM_CONFIG_PATH`. The `ODPM_CONFIG_B64` environment variable path is removed.
- **Compose odoo service uses an exec-form entrypoint:** `python3 -m dev_project.inside_docker_app.run_odoo`. Shell one-liners (`bash -c 'cd && odoo-bin …'`) are no longer generated for the standard odoo path.
- **Removed CLI flag `--pip-install`.** Python dependencies are installed during container bootstrap from `requirements_txt` in `odpm.json` and merged transitive requirements.
- **Removed `Config.config_dict` and related legacy host configuration helpers.**
- **Removed legacy docker-compose template placeholders:** `{START_STRING}`, `{MAPPED_VOLUMES}`, `{DEBUGGER_PORT_MAP}`, and embedded `healthcheck:` blocks. Outdated project templates are auto-renamed to `deprecated_*` when detected.
- **Pre-commit** runs via `python3 -m dev_project.inside_docker_app.run_pre_commit` instead of `/bin/bash -c`.

### Added

#### Architecture and orchestration

- **`OdpmPipeline`** — host-side entry orchestrating setup, prepare, optional CI image build, VS Code configuration, and compose up.
- **`ProjectMaterializer`** — dedicated prepare phase (git, templates, runtime config, compose generation) separated from container startup.
- **`Config` decomposition** — bootstrap phases, typed configuration slices (`UserSettingsState`, `ProjectSettingsState`, `DockerLayoutState`), thin facade (~150 lines).
- **`HostProjectContext`** and **`HostRuntimeState`** — read-only project snapshot and runtime compose state decoupled from JSON manifest.
- **`subprocess_runner`** — host subprocess calls with explicit `cwd=`; global `os.chdir` removed from the host path.
- **Custom exception hierarchy** (`PipelineError`, `ConfigError`, `GitError`, …) replacing scattered `sys.exit` calls.

#### Host ↔ container contract

- **`ContainerConfig` schema v1** with JSON reference schema, stdlib validation, and legacy v0 migration.
- **Runtime config file** `.odpm/runtime/config.json` (mounted on developer/server) or baked into CI images.
- **`ComposeServiceBuilder`** and **`StartCommand`** — structured exec-form compose commands instead of string-built shell pipelines.

#### Scenarios and policy

- **`ScenarioPolicy`** and third scenario **`ci`** (in addition to existing `developer` and `server`), selected via `ODPM_SCENARIO` in `.env`.
- Explicit **`HOST_USER` / `CONTAINER_USER`** identity handling per scenario.
- **`dev_mode` policy** (`dev_project/dev_mode.py`): Odoo `--dev` only in `developer`; ignored on `server`/`ci` with a warning; auto-adds `inotify` when `reload` or `all` is set.
- **`debugpy`** gated to the developer scenario only.
- **Venv modes:** `fresh` (developer/server) vs `baked` (ci) via `ScenarioPolicy.venv_mode`.

#### Git, dependencies, reproducibility

- **`.odpm/deps.lock.json`** (schema v1) and **`--update-lock`** — pin platform, developing project (remote git), and the full resolved dependency graph.
- **`--no-git-update`** — offline prepare using existing local repositories without fetch/checkout updates.
- **`DepsLockManager`** — load, apply, collect, verify, and save dependency locks; strict verification in CI scenario.
- **Enhanced dependency discovery** when `use_oca_dependencies` is enabled: `oca_dependencies.txt`, nested `odpm.json` at dependency roots, BFS transitive resolution via `dependency_resolver.py`; version compatibility checks (warn in developer, error in CI).

#### Distribution and developer experience

- **pip package** with console script **`odpm`** (`pyproject.toml`); legacy `odpm.py` copy mode still supported via `program_dir` resolution.
- **Plan (dry-run)** — `odpm plan` previews prepare and runtime steps without git materialization, writing runtime config or root compose, or `docker compose up`; `--plan` remains as a deprecated alias. Step outcomes (`run`, `update`, `noop`, `skip`) with reasons; optional compose stack probe for `compose.up` and `--force-recreate` prediction; `--plan-no-docker`, `--plan-show-diff` (unified diffs for runtime config, compose, dockerignore), `--plan-format json` (stdout for scripting), `--plan-strict` (non-zero exit when required steps would change). Table output is logged; JSON is printed to stdout. Plan mode does not upgrade templates under `.odpm/` (a normal `odpm` run still syncs them). Unless `--plan-no-docker` is set, odpm may probe the local compose stack to predict `compose.up`.
- **Non-interactive mode** — documented CI/script workflow when stdin is not a TTY.
- **`.dockerignore` workflow** — template in `.odpm/dockerignore`, regenerated at project root on each run.
- **Template auto-upgrade** — marker-based detection; outdated templates renamed to `deprecated_*`.

#### Module decomposition

- **Host:** `git/` package (`GitRepoCoordinator`, operations, deps lock), `project_env/` package (templates, compose, CI image, links, volume mapper, symlink manager).
- **Container:** `odoo_checker/` package (database, admin, i18n, SQL), `run_odoo`, `run_pre_commit`, library-only `container_bootstrap`.
- **CI image build** — `Dockerfile.ci`, baked runtime config in build context, `odpm --build-image` (ci scenario only).

#### Quality assurance

- **597 tests** in `unittest discover` (7 skipped opt-in Docker integration tests by default).
- **Plan-safe setup** — `odpm plan` loads configuration without upgrading `.odpm/` templates; normal runs still sync project templates on startup.
- **Stale odoo.conf recovery** — `odpm --skip-start` regenerates project `odoo.conf` when Docker DB settings are missing (for example after upgrading from layouts that never wrote `db_host`).
- **`dev_project/prepare/` package** — prepare-phase registry split from monolithic `prepare_registry.py`; shim re-exports preserve existing imports and test patch paths.
- **`dev_project/host/` package** — host context, runtime state, user `.env`, and CLI (`host/cli/`); legacy `host_cli/` and `host_*.py` import paths remain as shims.
- **`dev_project/compose/` package** — compose service builder, start command, YAML render, generator, and runtime helpers; legacy `compose_*.py`, `start_command.py`, and `project_env.compose` import paths remain as shims.
- **`dev_project/plan/` package** — plan core types, planner, CLI helpers, formatters, diffs, and compose/runtime preview; legacy `plan_*.py` import paths remain as shims.
- **`OdpmCliArgs` typed CLI** — frozen dataclass with `from_namespace` bridge and `parse_cli_args()`; host pipeline (`OdpmPipeline`, prepare/plan/config paths) uses `OdpmCliArgs` end-to-end; `Namespace` remains only in `parse_args()` and container dispatch shim.
- **Native `odpm plan` subparser** — shared argparse parent parser; `odpm plan --skip-start` parses without argv rewrite; global `--plan` remains a deprecated alias with a warning.
- **GitHub Actions CI** (`.github/workflows/ci.yml`) — unit suite on every push/PR to `4.0-beta` and `main` (Python 3.10 and 3.12); manual re-run via **workflow_dispatch**.
- **GitHub Actions Docker CI** (`.github/workflows/ci-docker.yml`) — compose smoke on every push/PR (`odpm --skip-start` on minimal fixture + `docker compose config`); full golden-path nightly, on **workflow_dispatch**, or PR label `run-docker`.
- **Opt-in Docker integration tests:** CI image build, golden-path compose + HTTP 200 (`ODPM_RUN_DOCKER_INTEGRATION=1`).
- **Scripts:** `scripts/verify_ci_scenario.sh`, `scripts/run_compose_smoke_test.sh`, `scripts/run_golden_path_test.sh`, `scripts/verify_dev_mode_flags.sh`, `scripts/verify_dev_mode_autoreload.sh`.

### Changed

- Runtime configuration is written to `.odpm/runtime/config.json` on the host (developer/server) or embedded in CI images.
- Git materialization and platform build-date handling centralized in `GitRepoCoordinator`.
- Dependency resolution is a single-pass BFS via `DependencyMaterializer` and `dependency_resolver.py`.
- Compose stack may start without `--force-recreate` when the existing stack is healthy (`compose/runtime`).
- Deprecated project artifacts (`config.json`, old compose/dockerfile markers) are renamed to `deprecated_*` with warnings.
- Unified host logging in `dev_project.logging` (container re-export shim retained temporarily).
- **Developer port release decoupled from `check_system`.** New prepare step `docker.ports.release` always runs in the developer scenario before compose and stops containers occupying configured odoo/debugger/postgres/gevent ports; `docker.engine.check` (git/docker beginner checks) remains gated by `check_system`.
- **Production imports use canonical package paths.** `ProjectMaterializer`, `OdpmPlanner`, `prepare/execute`, and `plan/runtime_preview` import from `dev_project.prepare`, `dev_project.git.deps_lock_manager`, and `dev_project.plan.compose_preview` instead of root shims `prepare_registry`, `plan_compose_preview`, and `plan_runtime_preview`.
- **Unit tests patch canonical modules.** Migrated `@patch` targets from root shims (`prepare_registry`, `compose_runtime`, `plan_format`, …) to `dev_project.compose.*`, `dev_project.plan.*`, `dev_project.prepare.*`, and `dev_project.config.payload`; supporting call sites in compose/plan/prepare packages now resolve stack health and runtime config without self-shim hops.
- **Plan preview layer unified.** `preview_runtime_config_text` and `prepare_runtime_config_for_compose_preview` live in `plan/compose_preview.py`; `plan/preview.py` re-exports compose and runtime preview helpers. `prepare/steps_compose.py` and `prepare/runtime.py` import canonical plan/compose modules directly (no `prepare_registry` in `prepare/`).
- **`SystemCheckPolicy` centralizes host check gating.** New `dev_project/system_check_policy.py` defines `beginner_git`, `beginner_docker`, `developer_port_release`, `compose_validate`, and `file_system_on_init`; `SystemChecker`, prepare docker steps, and pipeline setup read the policy instead of ad-hoc `check_system` / scenario checks.
- **Root shim imports emit `DeprecationWarning`.** Backward-compatible modules (`prepare_registry`, `plan_*`, `compose_*`, `host_*`, `host_cli/*`, `inside_docker_app/cli_params`, `inside_docker_app/parse_args`, `project_env.compose`) warn on import with the canonical replacement path; see README section **Migration 4.0→4.1 imports**. Shims are removed in 4.1.0.
- **`PrepareContext` injects prepare services.** `ProjectTemplates`, `ComposeGenerator`, and `ProjectLinks` are wired in `make_prepare_context` from `CreateProjectEnvironment` (or built for plan-only/mocked envs).
- **Prepare steps call injected services directly.** Template, compose, and project prepare steps execute via `ctx.templates`, `ctx.compose_generator`, and `ctx.links`; compose preview reads volume map and generator from the same context. Git checkout uses `ctx.links`.
- **`CreateProjectEnvironment` is runtime-only; protocols split.** Prepare operations live on `ProjectTemplates`, `ComposeGenerator`, and `ProjectLinks`; `CreateProjectEnvironment` implements `RuntimeProjectServicesProtocol` only (`PrepareProjectServicesProtocol` documents the prepare surface). Removed prepare delegate methods from `CreateProjectEnvironment`.

  > **Note (4.2):** `RuntimeProjectServicesProtocol` removed; runtime lives in `project_env.services` + `RuntimeCoordinator`. `PrepareProjectServicesProtocol` remains in `dev_project.protocols`. See [Unreleased] P2 cleanup.

### Fixed

- **`check_system: false` no longer skips port cleanup.** Regression after plan-safe docker check: occupied host ports (for example PostgreSQL on 5432) caused `compose up` bind failures when switching between odpm projects with `check_system` disabled.
- **Subprocess failures no longer silent on required commands.** Added `SubprocessError` and `run_or_raise()`; system checks and base image probe use fail-loud semantics; `docker container ls` errors surface as `SystemCheckError` during port release.

### Removed

- CLI flag `--pip-install`.
- Legacy shims and helpers listed under Breaking Changes.
- Base64 container config bootstrap (`ODPM_CONFIG_B64`).
- Default compose healthcheck block in the project template.
- Global `ODOO_SRC_DIR` workflow from the 4.0 documented model (platform checkout managed under `ODOO_PROJECTS_DIR`).

### Migration Guide (3.x → 4.0)

1. **Install odpm 4.0** (requires Python ≥ 3.10; on PEP 668 systems use a venv or `pipx`)
   ```bash
   pip install /path/to/odpm
   # or editable:
   pip install -e /path/to/odpm
   odpm --version
   ```
   Legacy mode: copy `odpm.py` and `dev_project/` from the `4.0-beta` branch.

2. **Regenerate project artifacts** from your odpm project directory:
   ```bash
   odpm --skip-start
   ```
   Or run `odpm` without `--skip-start` to regenerate and start containers.

3. **Review generated `docker-compose.yml`:**
   - Odoo `command` must be exec form with `run_odoo`.
   - Environment must include `ODPM_CONFIG_PATH=/run/odpm/config.json` with a read-only mount of `.odpm/runtime/config.json`.
   - No `{START_STRING}`, `{MAPPED_VOLUMES}`, or `{DEBUGGER_PORT_MAP}` placeholders.

4. **Remove imports of deleted shims** from custom scripts.

5. **Python dependencies:** list them in `odpm.json` → `requirements_txt`. Do not use `--pip-install`.

6. **CI scenario:** set `ODPM_SCENARIO=ci` in `.env`, run `odpm --build-image`, commit `.odpm/deps.lock.json` after `odpm --update-lock` when git dependencies change.

7. **Lock file:** for teams using pinned dependencies, run `--update-lock` once and commit `.odpm/deps.lock.json`.

See also [CHANGELOG-RU.MD](CHANGELOG-RU.MD) for the Russian version.

---

## [3.0.0] - 2023-01-11

This section documents the **3.x line** retroactively (branch `3.0`, active development through 2026). No separate changelog was maintained before 4.0; the entry below is derived from the codebase and git history.

### What odpm 3.0 was

odpm 3.0 is a **local Odoo development environment manager**: one command prepares Docker, clones Odoo and addon repositories, builds a Python virtual environment inside the container, generates VS Code debugger settings, and starts Odoo. The project manifest `odpm.json` in the developing repository describes platform version, dependencies, and Python requirements.

### Architecture (3.0)

- **Procedural entry point** — all prepare steps inline in `odpm.py` (~55 lines), then `os.chdir` and `os.system("docker compose up …")`.
- **Monolithic modules** — `host_config.py` (~490 lines), `host_project_env.py` (~430 lines), single `check_odoo.py` (~270 lines).
- **Configuration passed to the container as base64 JSON** embedded in a bash shell command (`StartStringBuilder` → `{START_STRING}` in compose).
- **29 Python modules** in `dev_project/`; **no automated test suite** in the repository.
- **Two usage scenarios:** `developer` (default) and `server` (restricted Postgres/debugger exposure). No dedicated `ci` scenario.

### Added (functional capabilities in 3.x)

#### Project setup

- **`--init`** with git URL, SSH URL, or `file://` local path; **`--branch`** for the developing project.
- **Manifest files:** `odpm.json` (project/platform/deps) and `user_settings.json` (per-developer preferences).
- **Init-time parameters:** `--odoo-version`, `--odoo-git-link`, `--platform-name`, `--python-version`, `--distro-name`, `--distro-version`, `--postgres-version`, `--requirements-txt`.
- **Auto-generated Dockerfile** for Debian (11/12/13) and experimental Ubuntu (20.04/22.04).
- **Auto-detection** of Odoo subprojects/modules; automatic `odoo.conf` updates.

#### Docker and environment

- **docker-compose.yml generation** with Postgres bind volume for data persistence.
- **Usage scenarios** `developer` and `server` stored in `.env` as `ODPM_SCENARIO`.
- **`.env` configuration:** ports, backup directory, projects directory, SSH key path, gevent port.
- **System checks:** git, docker, docker-compose, free disk space, busy ports, docker group GID.
- **`--build-image`** for building a project Docker image (simpler flow than 4.0 CI scenario).

#### Git and dependencies

- Clone/update platform Odoo, developing project, and `dependencies` from `odpm.json`.
- **`--odoo-build-date`** for nightly platform checkout by date.
- Alternative Odoo source download (nightly archive) when cloning is impractical.
- **Experimental `use_oca_dependencies`:** read `oca_dependencies.txt` and pull OCA dependency repositories.
- **Experimental `create_module_links`:** symlinks into `odoo/addons` for IDE import resolution.
- Scan Python `external_dependencies` from Odoo module manifests.

#### Odoo developer CLI (host flags → container)

- Database and modules: `-d`, `-i`, `-u`, `-t` / `--test`, `--screencasts`.
- **`--odoo-bin`** passthrough for arbitrary odoo-bin arguments.
- **`scaffold`** subcommand for module generation from templates.
- Database tools: `--get-dbs-list`, `--db-backup`, `--db-restore`, `--db-drop`.
- Translations: `--translate`, **`--export-po-files`**.
- **`--set-admin-pass`**, **`--sql-execute`**, **`--start-precommit`**.
- PostgreSQL readiness waiter; restore waiter for database operations.
- Odoo **19.0** support (services model, export po, translate fixes).

#### Python environment

- **`--pip-install`** CLI flag to install Python packages from the host invocation.
- Virtual environment created/updated inside the container on startup.

#### IDE and documentation

- VS Code **`launch.json`** and **`settings.json`** for debugpy remote attach.
- Interactive first-run `.env` questionnaire.
- Bilingual documentation (README EN/RU) and gettext i18n.

### Limitations carried into 4.0 (addressed there)

- No reproducible git lock file, no `--no-git-update`, no `--plan`.
- No CI scenario with baked venv and structured CI image pipeline.
- No typed/versioned container configuration contract.
- Shell-based compose command and base64 config transfer.
- No pip-installable package; copy `odpm.py` + `dev_project/` manually.
- No automated regression test suite in the odpm repository.

---

## [2.0.0] and earlier

See git history on branches `2.0`, `2.5`, and `3.0` for early evolution from `config.json` to `odpm.json` and Docker-based workflows.
