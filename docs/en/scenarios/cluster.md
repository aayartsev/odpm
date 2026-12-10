# Cluster scenario (`cluster`)

> **AI-translated** from Russian.

The **`ODPM_SCENARIO=cluster`** variable builds a **ready-made image** of the project for a Kubernetes cluster: one pod serves one client (tenant) with its own pre-created PostgreSQL database. The build is the same as in the [`ci`](ci.md) scenario, but **the image contains no passwords at all**: the pod receives every secret through environment variables or files mounted by the cluster from a Secret.

## Purpose

- The platform creates the client database and a PostgreSQL account (without `CREATEDB`) in advance.
- The pod starts from the image without extra scripts: odpm checks the connection, initializes an empty database in place, and starts Odoo.
- Several pods of one client may start at the same time: the database is initialized once, under a lock.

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
| `PGDATABASE` | Client database name when the command has no `-d`. | — (required) |
| `ODOO_ADMIN_PASSWD` / `ODOO_ADMIN_PASSWD_FILE` | Odoo master password (database manager). | random on every start, with a warning in the log |
| `ODPM_DB_ADMIN_LOGIN` / `ODPM_DB_ADMIN_LOGIN_FILE` | Administrator login for the first database initialization. | login from `user_settings.json` |
| `ODPM_DB_ADMIN_PASSWORD` / `ODPM_DB_ADMIN_PASSWORD_FILE` | Administrator password for the first database initialization. | — (required when the database is empty) |
| `ODPM_PG_WAIT_TIMEOUT` | Seconds to wait for PostgreSQL. | `60` |
| `ODPM_DB_INIT_LOCK_TIMEOUT` | Seconds to wait while another pod initializes the database. | `900` |
| `ODPM_ODOO_CONF_D` | Directory with extra `*.conf` files. | `/etc/odoo/conf.d` |
| `ODPM_RUNTIME_DIR` | Where the effective `odoo.conf` is written (must be writable). | `/tmp/odpm` |

The `…_FILE` form reads the value from a file (for example mounted from a Secret); when both are set, the variable itself wins.

## What happens when the pod starts

1. The database name is taken from `-d` in the command, otherwise from `PGDATABASE`. Operations baked into the image at build time (`--db-restore`, `--db-drop`, `--sql-execute`, …) are **not run**; a warning is logged.
2. `conf.d/*.conf` files are applied over the image `odoo.conf` in name order. Keys managed by odpm (`db_*`, `dbfilter`, `list_db`, `db_system`, `admin_passwd`, `addons_path`, `data_dir`, `http_port`) are rejected in `conf.d`. The effective options are logged with passwords hidden.
3. odpm waits for PostgreSQL and checks the login **to the client database only**; the `postgres` system database is not needed. Error messages state where each value came from (conf field, `PG*`, or default).
4. The pod takes a lock on the client database and detects its state:

   | State | Sign | Action |
   |-------|------|--------|
   | Empty | no tables | initialized in place (`base` module, language, administrator) without `CREATE DATABASE` |
   | Ready | `base` module installed | nothing changes |
   | Partial | tables exist but `base` is not installed | the pod stops with code 13 |

5. Odoo starts with the effective `odoo.conf` and `-d <database>`. Odoo becomes the main container process and shuts down cleanly on `SIGTERM`.

## Exit codes

| Code | Cause | What to do |
|------|-------|------------|
| 10 | PostgreSQL unreachable within `ODPM_PG_WAIT_TIMEOUT`, or the init lock was not acquired in time | check address and network; a restart helps |
| 11 | login failed: wrong password, missing role, `pg_hba.conf` rejection | check the Secret |
| 12 | the client database does not exist | create it before the pod starts |
| 13 | the database is partially initialized (including after a failed initialization) | restore from a backup or recreate it empty |
| 14 | invalid pod configuration: no database name, no administrator password for an empty database, forbidden key in `conf.d`, non-numeric timeout | fix the configuration; a restart will not help |

## Cluster requirements

- The client account owns the client database (on PostgreSQL 15+ this decides the rights on the `public` schema).
- Create the `pg_trgm` and `unaccent` extensions in advance; without them Odoo only warns.
- **Odoo 20 and newer:** no login to `postgres` is needed; odpm makes Odoo use the client database as its system database (`db_system`).
- **Odoo 19 and older:** Odoo itself connects to `postgres` when started with `-d` and for background jobs, so the account must keep `CONNECT` on it (PostgreSQL grants it to everyone by default). odpm's own checks do not use `postgres`.
- Keep the Odoo data directory (`/home/odoo/.local/share/Odoo`, attachment storage) on a persistent volume when attachments are stored as files.
- `/tmp` must be writable (it holds `ODPM_RUNTIME_DIR`); the root filesystem can be read-only when `/tmp` and the data directory are separate volumes.

### Why `dbfilter` is empty

The pod serves exactly one database passed with `-d`. A non-empty `dbfilter` (such as `^%d$`) makes Odoo list databases by connecting to `postgres`; the client account may lack that right, and the site stops opening.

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

See also: [`ci` scenario](ci.md), [scaling](scaling.md), [odoo.conf](../reference/odoo-conf.md), [`.env` variables](../reference/env-dotenv.md).
