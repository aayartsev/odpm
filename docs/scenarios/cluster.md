# Сценарий кластера (`cluster`)

Переменная **`ODPM_SCENARIO=cluster`** собирает **готовый образ** проекта для запуска в Kubernetes-кластере: один под — один клиент (тенант) со своей заранее созданной базой PostgreSQL. Сборка та же, что в сценарии [`ci`](ci.md), но **в образе нет ни одного пароля**: всё секретное под получает переменными окружения или файлами, которые кластер монтирует из Secret.

## Назначение

- Платформа заранее создаёт базу клиента и учётную запись PostgreSQL (без права `CREATEDB`).
- Под стартует из образа без дополнительных скриптов: odpm проверяет подключение, при пустой базе заполняет её на месте и запускает Odoo.
- Несколько подов одного клиента могут стартовать одновременно: заполнение базы выполняется один раз под блокировкой.

## Сборка образа

Как в `ci` (слои ADR-027), с тем же списком разрешённых команд:

```bash
export ODPM_SCENARIO=cluster
odpm prepare --stop-after sources
odpm build --image-tag registry.example.com/client-odoo:20.0 --image-push
```

| Область | Как устроено |
|---------|--------------|
| **Имя образа по умолчанию** | `…-cluster:latest` (в `ci` — `…-ci:latest`); `--image-tag` используется как есть. |
| **Пароли** | Из `config.json` в образе убираются пароль базы, главный пароль Odoo (`admin_passwd`) и пароль администратора; `secrets.json` в образ не копируется. Если известное значение секрета найдено в файлах контекста сборки, сборка останавливается. |
| **`odoo.conf` в образе** | Поля `db_host` / `db_port` / `db_user` / `db_password` пустые; `dbfilter` пустой; `list_db = False`. Значения по умолчанию: `http_interface = 0.0.0.0`, `proxy_mode = True`, `db_maxconn = 8`, `logfile` пустой (журнал в stdout), `test_enable = False`; их можно переопределить в `scenarios.cluster.odoo_conf` манифеста или в `conf.d`. |
| **Команда запуска** | В образе задан `CMD`: `python3 -m dev_project.inside_docker_app.run_odoo -- <odoo>/odoo-bin`. Путь к `odoo.conf` и имя базы добавляются при старте. |
| **Пользователь** | Odoo работает не от root (`USER odoo` из слоя app). |

Команды `odpm up`, `scaffold` и стековые `database backup|restore|drop|list` в `cluster` запрещены — как в `ci` ([ADR-017](https://github.com/aayartsev/odpm/blob/4.8.0-dev/docs/contributing/adr-017-ci-prepare-only-policy.md)).

## Переменные пода

| Переменная | Назначение | По умолчанию |
|------------|------------|--------------|
| `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD` | Подключение к PostgreSQL (стандартные переменные `libpq`, их же читает Odoo). Непустое поле в `odoo.conf` важнее переменной. | `localhost`, `5432` |
| `PGDATABASE` | Имя базы клиента, если в команде нет `-d`. | — (обязательно) |
| `ODOO_ADMIN_PASSWD` / `ODOO_ADMIN_PASSWD_FILE` | Главный пароль Odoo (менеджер баз). | случайный на каждый старт, с предупреждением в журнале |
| `ODPM_DB_ADMIN_LOGIN` / `ODPM_DB_ADMIN_LOGIN_FILE` | Логин администратора при первом заполнении базы. | логин из `user_settings.json` |
| `ODPM_DB_ADMIN_PASSWORD` / `ODPM_DB_ADMIN_PASSWORD_FILE` | Пароль администратора при первом заполнении базы. | — (обязателен, если база пустая) |
| `ODPM_PG_WAIT_TIMEOUT` | Сколько секунд ждать PostgreSQL. | `60` |
| `ODPM_DB_INIT_LOCK_TIMEOUT` | Сколько секунд ждать, пока другой под заполняет базу. | `900` |
| `ODPM_ODOO_CONF_D` | Каталог добавочных файлов `*.conf`. | `/etc/odoo/conf.d` |
| `ODPM_RUNTIME_DIR` | Куда записать итоговый `odoo.conf` (каталог должен быть доступен на запись). | `/tmp/odpm` |

Вариант `…_FILE` читает значение из файла (например смонтированного из Secret); если заданы оба, побеждает сама переменная.

## Что происходит при старте пода

1. Определяется имя базы: `-d` из команды, иначе `PGDATABASE`. Операции, вшитые в образ при сборке (`--db-restore`, `--db-drop`, `--sql-execute` и т. п.), **не выполняются** — в журнале предупреждение.
2. На `odoo.conf` из образа накладываются файлы `conf.d/*.conf` по порядку имён. Ключи, которыми управляет odpm (`db_*`, `dbfilter`, `list_db`, `db_system`, `admin_passwd`, `addons_path`, `data_dir`, `http_port`), в `conf.d` запрещены. Итоговые параметры пишутся в журнал, пароли скрыты.
3. Ожидание PostgreSQL и проверка входа **только в базу клиента** — служебная база `postgres` не нужна. При ошибке в сообщении указано, откуда взято каждое значение (поле conf, `PG*` или значение по умолчанию).
4. Под берёт блокировку на базу клиента и определяет её состояние:

   | Состояние | Признак | Действие |
   |-----------|---------|----------|
   | Пустая | нет таблиц | заполняется на месте (модуль `base`, язык, администратор) без `CREATE DATABASE` |
   | Готовая | модуль `base` установлен | ничего не меняется |
   | Частичная | есть таблицы, но `base` не установлен | под останавливается с кодом 13 |

5. Запускается Odoo с итоговым `odoo.conf` и `-d <база>`. Odoo становится главным процессом контейнера и сам корректно завершается по `SIGTERM`.

## Коды выхода

| Код | Причина | Что делать |
|-----|---------|------------|
| 10 | PostgreSQL недоступен за `ODPM_PG_WAIT_TIMEOUT` или не дождались блокировки заполнения | проверить адрес и сеть; перезапуск поможет |
| 11 | ошибка входа: неверный пароль, нет роли, запрет в `pg_hba.conf` | проверить Secret |
| 12 | базы клиента нет | создать базу до старта пода |
| 13 | база заполнена частично (в том числе после неудачного заполнения) | восстановить из копии или пересоздать пустой |
| 14 | неверная настройка пода: нет имени базы, нет пароля администратора для пустой базы, запрещённый ключ в `conf.d`, нечисловой таймаут | исправить настройку; перезапуск не поможет |

## Требования к кластеру

- Владелец базы клиента — учётная запись клиента (в PostgreSQL 15 и выше от этого зависят права на схему `public`).
- Расширения `pg_trgm` и `unaccent` лучше создать заранее; без них Odoo только предупреждает.
- **Odoo 20 и новее:** вход в базу `postgres` не нужен — odpm указывает Odoo служебной базой саму базу клиента (`db_system`).
- **Odoo 19 и старше:** сам Odoo при старте с `-d` и для фоновых заданий подключается к базе `postgres`, поэтому у учётной записи должно остаться право `CONNECT` на неё (в PostgreSQL оно выдано всем по умолчанию). Проверки odpm базу `postgres` не используют.
- Каталог данных Odoo (`/home/odoo/.local/share/Odoo`, хранилище вложений) — на постоянном томе, если вложения хранятся в файлах.
- Запись нужна в `/tmp` (там `ODPM_RUNTIME_DIR`); корневую файловую систему можно сделать только для чтения, если `/tmp` и каталог данных — отдельные тома.

### Почему `dbfilter` пустой

Под обслуживает ровно одну базу, переданную через `-d`. Непустой `dbfilter` (например `^%d$`) заставляет Odoo перечислять базы через подключение к `postgres` — у учётной записи клиента такого права может не быть, и сайт перестаёт открываться.

## Пример Deployment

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
            failureThreshold: 90   # первое заполнение базы может идти несколько минут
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

Проверка запуска (`startupProbe`) должна ждать дольше, чем длится первое заполнение базы, иначе кластер перезапустит под посреди заполнения (он остановится с кодом 13, и базу придётся пересоздать). Маршрут `/web/health` есть в Odoo 16 и новее.

См. также: [сценарий `ci`](ci.md), [масштабирование](scaling.md), [odoo.conf](../reference/odoo-conf.md), [переменные `.env`](../reference/env-dotenv.md).
