# ADR-019: Kaniko base + final image build

## Status

Accepted (4.7).

## Context

ADR-016 added Kaniko for the **final** CI image but left base image on `docker build` / `docker image inspect`. Daemonless CI still needed a pullable base. Builder selection now comes from layered `.env` (ADR-017).

## Decision

1. **`ImageBuildBackend` for base** — [`BaseImageBuilder`](../../dev_project/project_env/base_image.py) builds via the same factory as final (`docker` / `kaniko`).
2. **Registry prefix** — `ODPM_BASE_IMAGE_REGISTRY`; `ConfigPaths.resolve_base_image_ref(registry=…)` → `{registry}/{local}:{latest}`.
3. **Push policy (locked):**
   - `docker`: local tag, no base push;
   - `kaniko`: base **always** `push=True`; missing registry → fail-fast before build;
   - final push remains `--image-push` / `ODPM_CI_IMAGE_PUSH` only.
4. **Exists check (skip only when both hold):**
   - **Presence:** kaniko/registry → `crane digest` on the base `image_ref`; docker builder → `docker image inspect`.
   - **Identity stamp** (`.odpm/base_image_identity.json`, gitignored): equality for skip uses `dockerfile_sha256`, uid/gid/user, profile, `image_ref` — **not** `digest`.
   - **No stamp** while the registry tag exists → **rebuild** (`missing_identity_stamp`), never “write stamp and skip”.
   - **Stamp without presence** → rebuild.
   - **Digest drift:** if the stamp already stores `digest` and the live digest differs → rebuild (`base_digest_drift`); do not silently overwrite the stamp.
   - After a successful build (or skip with no prior digest), write/update `digest` on the stamp.
5. **Layered CI images (ADR-027):** `odpm image base ensure` is the explicit base stage; `odpm build` runs base → platform → venv → optional deps → app (no monolithic final `dockerfile_ci` with in-app bake venv). Kaniko/docker backends unchanged.
6. Platform/app Dockerfiles `FROM` resolved base / parent layer refs via the same builder factory.
7. **Noninteractive apt in base templates:** `ENV DEBIAN_FRONTEND=noninteractive` plus `apt-get -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" --fix-missing install …` in all `debian_*_dockerfile*` profiles. Needed for kaniko `direct`, where the executor may see host `/etc` (e.g. existing `sudo.conf`) and otherwise blocks on a conffile prompt without a TTY. Installing `sudo` uses explicit `apt-get clean` / list wipe / `update` retries (no `$i` loop — Dockerfile `$$` broke the failure path). Placeholder `{APT_SOURCES_SETUP}` is filled at render time from `DEBIAN_APT_ARCHIVE_VERSIONS`: EOL Debian releases rewrite apt sources to `archive.debian.org` (and disable `Valid-Until`) so security/main pools that 404 on live mirrors still install. Adding a version to that frozenset is an intentional maintainer step at the next EOL.
8. **Python 3.7 in Odoo 11 base image:** host odpm is Python ≥ 3.10, but the same `dev_project` tree is imported inside the container. `dev_project.__init__` calls `ensure_typing_backports()` so `Literal` / `Protocol` / `TypedDict` / `runtime_checkable` resolve via `typing_extensions` when missing from `typing`. Debian 11 Dockerfile installs `typing_extensions`; rebuild the base image after template upgrade. Container-side modules that use PEP 604 `X | Y` (or PEP 585 `list[...]`) in annotations must keep `from __future__ import annotations` so those forms are not evaluated at import time on 3.7.
9. **Host `statoverride` / `messagebus`:** kaniko `direct` can also expose host `/var/lib/dpkg/statoverride` (e.g. dbus → group `messagebus`). All base templates ensure that group exists before `apt-get install sudo`: `(getent group messagebus >/dev/null || groupadd -r messagebus)`.

## Consequences

- Full daemonless path: prepare + kaniko base push + kaniko final.
- Extends ADR-016 (base backend was previously out of scope).
- Manual kaniko smoke stays checklist-only; opt-in docker integration unchanged.

## References

- ADR-016, ADR-017, ADR-018
- [docs/scenarios/ci.md](../scenarios/ci.md)
