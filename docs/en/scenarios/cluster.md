# Cluster scenario (`cluster`)

> **AI-translated** from Russian.

The **`ODPM_SCENARIO=cluster`** variable builds a **ready-made image** of the project for a Kubernetes cluster. Each client (tenant) lives in its own pre-created PostgreSQL database. The build is the same as in the [`ci`](ci.md) scenario, but **the image contains no passwords at all**: the pod receives every secret through environment variables or files mounted by the cluster from a Secret.

## Purpose

- The platform creates the client database and a PostgreSQL account (without `CREATEDB`) in advance.
- The pod starts from the image without extra scripts: odpm checks the connection, initializes an empty database in place, and starts Odoo.
- Several pods of one client may start at the same time: the database is initialized once, under a lock.
- The same image works in three roles: one shared Odoo for many clients, a pod per client, and a database preparation job (see [modes](#modes)).

## Modes

`ODPM_INSTANCE_MODE` sets the instance mode, `ODPM_RUN_MODE` sets the run mode.

| Mode | What the pod does | Database name |
|------|-------------------|---------------|
| `shared` + `odoo` | one Odoo serves **all** client databases of the project role and picks the database by the site address (`dbfilter = ^%d$`: `acme.example.com` → database `acme`). Odoo 16 and newer only. | no `-d`; `PGDATABASE` is ignored with a warning |
| `single` + `odoo` | a pod per client, as before | `-d` or `PGDATABASE` |
| any + `bootstrap_only` | preparation job: initializes an empty database, installs and updates modules and **exits** without starting the server | `-d` only |

Without `ODPM_INSTANCE_MODE`: `-d` or `PGDATABASE` present → `single`, otherwise `shared`; a warning is logged. In the preparation job the instance mode only affects the effective `odoo.conf`.

What changes in `shared`:

- `dbfilter = ^%d$`; it cannot be set in `conf.d`, only with `ODPM_DBFILTER` — for example `^aktta_%d$` when database names start with a project prefix (then `acme.example.com` → database `aktta_acme`).
- `db_user` is not written to `odoo.conf`: Odoo 16+ lists only databases owned by the connection role, and the connection uses `PGUSER`. So `PGUSER` is required (otherwise code 14).
- The role needs login to the `postgres` database (Odoo lists databases through it); odpm checks this at start.
- Defaults `workers = 2` and `gevent_port = 8072` (websocket port). Order: mode defaults, then the manifest `scenarios.cluster.odoo_conf`, then `conf.d`. Values from the project's own `odoo.conf` are weaker than mode defaults.

### Modules: the preparation job

Project modules are installed and updated only by the preparation job. The platform passes the lists:

| Variable | Value |
|----------|-------|
| `ODPM_INIT_MODULES` | modules to install, comma-separated; `all` is not supported (code 14). Without it an empty database gets only `base`. |
| `ODPM_UPDATE_MODULES` | `all` or modules to update |

Names are checked against the image addons directories before PostgreSQL is contacted: an unknown module gives code 14. In run mode `odoo` both variables are ignored with a warning (a server pod does not fail on a variable from a shared set); a `single` pod installs only `base` on an empty database.

Preparation job actions (all under one lock per database):

| Database state | Action | Code |
|----------------|--------|------|
| missing | — | 12 |
| partially initialized | — | 13 |
| empty | initialization (needs `ODPM_DB_ADMIN_PASSWORD`, otherwise 14), install `ODPM_INIT_MODULES`; the update is skipped — everything was just installed | 0 |
| ready | install modules from `ODPM_INIT_MODULES` that are missing, then update `ODPM_UPDATE_MODULES`; the administrator password is neither read nor changed | 0 |
| ready, no variables | nothing | 0 |
| install or update error | — | 15 |
| lost PostgreSQL connection, deadlock, statement or lock timeout | — | 10, a retry helps |

- A module from `ODPM_UPDATE_MODULES` that is not installed in the database is skipped with a warning.
- Before installing and updating, the job waits for the running cron job of that database (at most `ODPM_DB_INIT_LOCK_TIMEOUT`).
- The log lists installed and updated modules and the time of each step.
- After code 15 some modules may stay installed (Odoo commits after each module); Odoo resets unfinished states itself. What to do: when **creating a client** (the database was empty), recreate the database empty and rerun the job; when **updating** a ready database, roll back from a backup.
- Language and country of a new database come from the manifest `database` section; demo data from `create_demo` in `user_settings.json` of the environment where the image is built (off by default). With demo on, new modules load demo data too.
- The platform keeps the module list (for example in instance values). The [deploy marker](../reference/deploy-marker.md) output (`ODPM_INIT_MODULES`, `ODPM_UPDATE_MODULES`) fits directly.

Recommended rollout order for a new version: backup → preparation jobs for all databases → roll out the pods. While a database is updated its site may respond slowly: table structure changes wait for long queries, and new queries queue behind them.

The Kubernetes job deadline (`activeDeadlineSeconds`) must exceed `ODPM_PG_WAIT_TIMEOUT` + 3 × `ODPM_DB_INIT_LOCK_TIMEOUT` (the database lock and two cron waits) + install and update time — more than 2760 seconds plus the work time with default values. Otherwise Kubernetes stops the job before odpm returns code 10.

## Building the image

Same as `ci` (ADR-027 layers), with the same list of allowed commands:

```bash
export ODPM_SCENARIO=cluster
odpm prepare --stop-after sources
odpm build --image-tag registry.example.com/client-odoo:20.0 --image-push
```

| Area | How it works |
|------|--------------|
| **Default image name** | `…-cluster:latest` (`…-ci:latest` in `ci`); `--image-tag` is used as given. |
| **Passwords** | The database password, the Odoo master password (`admin_passwd`), and the administrator password are removed from `config.json` in the image; `secrets.json` is not copied. If a known secret value is found in the build context files, the build stops. |
| **`odoo.conf` in the image** | `db_host` / `db_port` / `db_user` / `db_password` are empty; `dbfilter` is empty; `list_db = False`. Defaults: `http_interface = 0.0.0.0`, `proxy_mode = True`, `db_maxconn = 8`, empty `logfile` (log to stdout), `test_enable = False`; override them in `scenarios.cluster.odoo_conf` of the manifest or in `conf.d`. |
| **Start command** | The image sets `CMD`: `python3 -m dev_project.inside_docker_app.run_odoo -- <odoo>/odoo-bin`. The `odoo.conf` path and the database name are added at start. |
| **User** | Odoo does not run as root (`USER odoo` from the app layer). |

`odpm up`, `scaffold`, and stack `database backup|restore|drop|list` are rejected in `cluster`, as in `ci` ([ADR-017](https://github.com/aayartsev/odpm/blob/4.8.0-dev/docs/contributing/adr-017-ci-prepare-only-policy.md)).

## Pod variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD` | PostgreSQL connection (standard `libpq` variables, Odoo reads them too). A non-empty field in `odoo.conf` wins over the variable. | `localhost`, `5432` |
| `PGDATABASE` | Client database name in `single` when the command has no `-d`. Not used in `shared` or by the preparation job. | — |
| `ODPM_INSTANCE_MODE` | `single` or `shared` (see [modes](#modes)). | from `-d` / `PGDATABASE` |
| `ODPM_RUN_MODE` | `odoo` — start the server; `bootstrap_only` — prepare the database and exit. | `odoo` |
| `ODPM_INIT_MODULES` | Modules the preparation job installs, comma-separated. | — (`base` only) |
| `ODPM_UPDATE_MODULES` | `all` or modules the preparation job updates. | — |
| `ODPM_DBFILTER` | Replaces `dbfilter` in `shared`; ignored in `single`. | `^%d$` |
| `ODOO_ADMIN_PASSWD` / `ODOO_ADMIN_PASSWD_FILE` | Odoo master password (database manager). | random on every start, with a warning in the log |
| `ODPM_DB_ADMIN_LOGIN` / `ODPM_DB_ADMIN_LOGIN_FILE` | Administrator login for the first database initialization. | login from `user_settings.json` |
| `ODPM_DB_ADMIN_PASSWORD` / `ODPM_DB_ADMIN_PASSWORD_FILE` | Administrator password for the first database initialization. | — (required when the database is empty) |
| `ODPM_PG_WAIT_TIMEOUT` | Seconds to wait for PostgreSQL. | `60` |
| `ODPM_DB_INIT_LOCK_TIMEOUT` | Seconds to wait while another pod initializes the database, and for a running cron job before module install or update. | `900` |
| `ODPM_ODOO_CONF_D` | Directory with extra `*.conf` files. | `/etc/odoo/conf.d` |
| `ODPM_RUNTIME_DIR` | Where the effective `odoo.conf` is written (must be writable). | `/tmp/odpm` |

The `…_FILE` form reads the value from a file (for example mounted from a Secret); when both are set, the variable itself wins.

## What happens when the pod starts

1. Modes and the database name are resolved (see [modes](#modes)); the Odoo version for `shared` and module names are checked. Every configuration error (code 14) surfaces at this step, before PostgreSQL is contacted. Operations baked into the image at build time (`--db-restore`, `--db-drop`, `--sql-execute`, …) are **not run**; a warning is logged.
2. Mode defaults, then `conf.d/*.conf` files in name order, are applied over the image `odoo.conf`. Keys managed by odpm (`db_*`, `dbfilter`, `list_db`, `db_system`, `admin_passwd`, `addons_path`, `data_dir`, `http_port`) are rejected in `conf.d`. One log line shows the modes, the database, the websocket port, `PG*` sources, and the effective options with passwords hidden.
3. odpm waits for PostgreSQL and checks the login. In `single` — **to the client database only**; the `postgres` system database is not needed. In `shared` — to `postgres` (the preparation job also checks the client database). Error messages state where each value came from (conf field, `PG*`, or default).
4. In `shared` with run mode `odoo` client databases are not touched — go to step 5. Otherwise the pod takes a lock on the client database and detects its state:

   | State | Sign | Action |
   |-------|------|--------|
   | Empty | no tables | initialized in place (`base` module, language, administrator) without `CREATE DATABASE` |
   | Ready | `base` module installed | nothing changes |
   | Partial | tables exist but `base` is not installed | the pod stops with code 13 |

   The preparation job then installs and updates modules (see [modules](#modules-the-preparation-job)) and exits with code 0.
5. Odoo starts with the effective `odoo.conf` (in `single` with `-d <database>`). Odoo becomes the main container process and shuts down cleanly on `SIGTERM`.

## Exit codes

| Code | Cause | What to do |
|------|-------|------------|
| 1 | unexpected error, including PostgreSQL running out of disk space | read the log; a retry alone will not help |
| 10 | PostgreSQL unreachable within `ODPM_PG_WAIT_TIMEOUT`, the init lock or a cron job was not released in time, lost connection / deadlock / statement timeout while installing modules | check address and network; a restart helps |
| 11 | login failed: wrong password, missing role, `pg_hba.conf` rejection, no permission to connect to the database (in `shared` — to `postgres`) | check the Secret and role rights |
| 12 | the client database does not exist (in `shared` — the `postgres` system database is missing) | create it before the pod starts |
| 13 | the database is partially initialized (including after a failed initialization) | restore from a backup or recreate it empty |
| 14 | invalid pod configuration: unknown mode, no database name, `-d` in `shared`, `shared` on Odoo below 16, no `PGUSER` in `shared`, unknown module, no administrator password for an empty database, forbidden key in `conf.d`, non-numeric timeout | fix the configuration; a restart will not help |
| 15 | installing or updating modules did not complete | when creating a client, recreate the empty database and rerun; when updating, roll back from a backup |

Codes 11 and 12 are detected from the PostgreSQL error text when it has no `SQLSTATE` code (connection errors usually have none), so the PostgreSQL server must answer in English: `lc_messages = C`.

## Cluster requirements

- The client account owns the client database (on PostgreSQL 15+ this decides the rights on the `public` schema).
- Create the `pg_trgm` and `unaccent` extensions in advance; without them Odoo only warns.
- **Odoo 20 and newer:** no login to `postgres` is needed in `single`; odpm makes Odoo use the client database as its system database (`db_system`).
- **Odoo 19 and older:** Odoo itself connects to `postgres` when started with `-d` and for background jobs, so the account must keep `CONNECT` on it (PostgreSQL grants it to everyone by default). odpm's own checks in `single` do not use `postgres`.
- **`shared`:** the role needs login to `postgres` on any Odoo version — Odoo lists the role's databases through it; odpm checks it at start (code 11).
- `lc_messages = C` on the PostgreSQL server (see [exit codes](#exit-codes)).
- Keep the Odoo data directory (`/home/odoo/.local/share/Odoo`, attachment storage) on a persistent volume when attachments are stored as files.
- `/tmp` must be writable (it holds `ODPM_RUNTIME_DIR`); the root filesystem can be read-only when `/tmp` and the data directory are separate volumes.

### Why `dbfilter` is empty in `single`

A `single` pod serves exactly one database passed with `-d`. A non-empty `dbfilter` (such as `^%d$`) makes Odoo list databases by connecting to `postgres`; the client account may lack that right, and the site stops opening.

## Deployment example

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: client-a-odoo
spec:
  replicas: 2
  selector:
    matchLabels: {app: client-a-odoo}
  template:
    metadata:
      labels: {app: client-a-odoo}
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 9999
        fsGroup: 9999
      terminationGracePeriodSeconds: 60
      containers:
        - name: odoo
          image: registry.example.com/client-odoo:20.0
          ports:
            - containerPort: 8069
          env:
            - {name: PGHOST, value: pg.example.svc}
            - {name: PGDATABASE, value: client_a}
            - name: PGUSER
              valueFrom: {secretKeyRef: {name: client-a-db, key: username}}
            - name: PGPASSWORD
              valueFrom: {secretKeyRef: {name: client-a-db, key: password}}
            - {name: ODOO_ADMIN_PASSWD_FILE, value: /run/secrets/odoo/master}
            - {name: ODPM_DB_ADMIN_PASSWORD_FILE, value: /run/secrets/odoo/admin}
          securityContext:
            allowPrivilegeEscalation: false
          startupProbe:
            httpGet: {path: /web/health, port: 8069}
            periodSeconds: 10
            failureThreshold: 90   # the first database initialization can take minutes
          livenessProbe:
            httpGet: {path: /web/health, port: 8069}
            periodSeconds: 30
          volumeMounts:
            - {name: secrets, mountPath: /run/secrets/odoo, readOnly: true}
            - {name: conf-d, mountPath: /etc/odoo/conf.d, readOnly: true}
            - {name: filestore, mountPath: /home/odoo/.local/share/Odoo}
            - {name: tmp, mountPath: /tmp}
      volumes:
        - name: secrets
          secret: {secretName: client-a-odoo}
        - name: conf-d
          configMap: {name: client-a-odoo-conf}
        - name: filestore
          persistentVolumeClaim: {claimName: client-a-filestore}
        - name: tmp
          emptyDir: {}
```

The `startupProbe` must wait longer than the first database initialization, otherwise the cluster restarts the pod mid-initialization (it then stops with code 13 and the database has to be recreated). The `/web/health` route exists in Odoo 16 and newer.

## Deployment example for `shared`

One instance for all databases of the project role: no `-d` and no `PGDATABASE`, websocket port 8072, and the `/websocket` route of the cluster entry point (Ingress) leads to it. Liveness and readiness probes use `/web/health`: the route needs no database (`auth='none'`), unlike a client address.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: project-odoo
spec:
  replicas: 2
  selector:
    matchLabels: {app: project-odoo}
  template:
    metadata:
      labels: {app: project-odoo}
    spec:
      securityContext: {runAsNonRoot: true, runAsUser: 9999, fsGroup: 9999}
      containers:
        - name: odoo
          image: registry.example.com/project-odoo:18.0
          ports:
            - {name: http, containerPort: 8069}
            - {name: websocket, containerPort: 8072}
          env:
            - {name: ODPM_INSTANCE_MODE, value: shared}
            - {name: PGHOST, value: pg.example.svc}
            - name: PGUSER
              valueFrom: {secretKeyRef: {name: project-db, key: username}}
            - name: PGPASSWORD
              valueFrom: {secretKeyRef: {name: project-db, key: password}}
            - {name: ODOO_ADMIN_PASSWD_FILE, value: /run/secrets/odoo/master}
            # - {name: ODPM_DBFILTER, value: '^aktta_%d$'}   # databases with a project prefix
          readinessProbe:
            httpGet: {path: /web/health, port: 8069}
          livenessProbe:
            httpGet: {path: /web/health, port: 8069}
            periodSeconds: 30
          volumeMounts:
            - {name: secrets, mountPath: /run/secrets/odoo, readOnly: true}
            - {name: conf-d, mountPath: /etc/odoo/conf.d, readOnly: true}   # e.g. workers = 4
            - {name: filestore, mountPath: /home/odoo/.local/share/Odoo}
            - {name: tmp, mountPath: /tmp}
      volumes:
        - {name: secrets, secret: {secretName: project-odoo}}
        - {name: conf-d, configMap: {name: project-odoo-conf}}
        - {name: filestore, persistentVolumeClaim: {claimName: project-filestore}}
        - {name: tmp, emptyDir: {}}
```

## Preparation job examples

Creating a client (the platform already created the empty database `acme`):

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: acme-bootstrap
spec:
  backoffLimit: 0
  activeDeadlineSeconds: 3600   # > ODPM_PG_WAIT_TIMEOUT + 3 × ODPM_DB_INIT_LOCK_TIMEOUT + work
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: bootstrap
          image: registry.example.com/project-odoo:18.0
          args: ["python3", "-m", "dev_project.inside_docker_app.run_odoo", "--",
                 "/home/odoo/odoo/odoo-bin", "-d", "acme"]
          env:
            - {name: ODPM_INSTANCE_MODE, value: shared}
            - {name: ODPM_RUN_MODE, value: bootstrap_only}
            - {name: ODPM_INIT_MODULES, value: "sale_management,project_custom"}
            - {name: PGHOST, value: pg.example.svc}
            - name: PGUSER
              valueFrom: {secretKeyRef: {name: project-db, key: username}}
            - name: PGPASSWORD
              valueFrom: {secretKeyRef: {name: project-db, key: password}}
            - {name: ODPM_DB_ADMIN_PASSWORD_FILE, value: /run/secrets/odoo/admin}
```

Updating on a new version rollout is the same job with `ODPM_UPDATE_MODULES` (`all` or a list) instead of the administrator password, which a ready database does not need. Take the `odoo-bin` path from your image `CMD`.

See also: [`ci` scenario](ci.md), [scaling](scaling.md), [odoo.conf](../reference/odoo-conf.md), [`.env` variables](../reference/env-dotenv.md).
