# Сценарий кластера (`cluster`)

Переменная **`ODPM_SCENARIO=cluster`** собирает **готовый образ** проекта для запуска в Kubernetes-кластере. Клиенты (тенанты) живут каждый в своей заранее созданной базе PostgreSQL. Сборка та же, что в сценарии [`ci`](ci.md), но **в образе нет ни одного пароля**: всё секретное под получает переменными окружения или файлами, которые кластер монтирует из Secret.

## Назначение

- Платформа заранее создаёт базу клиента и учётную запись PostgreSQL (без права `CREATEDB`).
- Под стартует из образа без дополнительных скриптов: odpm проверяет подключение, при пустой базе заполняет её на месте и запускает Odoo.
- Несколько подов одного клиента могут стартовать одновременно: заполнение базы выполняется один раз под блокировкой.
- Один и тот же образ работает в трёх ролях: общий экземпляр Odoo на много клиентов, под на одного клиента и задача подготовки базы (см. [режимы](#режимы)).

## Режимы

Режим экземпляра задаёт `ODPM_INSTANCE_MODE`, режим запуска — `ODPM_RUN_MODE`.

| Режим | Что делает под | Имя базы |
|-------|----------------|----------|
| `shared` + `odoo` | один экземпляр Odoo обслуживает **все** базы клиентов роли проекта и выбирает базу по адресу сайта (`dbfilter = ^%d$`: `acme.example.com` → база `acme`). Только Odoo 16 и новее. | без `-d`; `PGDATABASE` игнорируется с предупреждением |
| `single` + `odoo` | под на одного клиента, как раньше | `-d` или `PGDATABASE` |
| любой + `bootstrap_only` | задача подготовки: заполняет пустую базу, ставит и обновляет модули и **выходит**, не запуская сервер | только `-d` |

Без `ODPM_INSTANCE_MODE`: если есть `-d` или `PGDATABASE` — `single`, иначе `shared`; в журнале предупреждение. Режим экземпляра в задаче подготовки влияет только на итоговый `odoo.conf`.

Что меняется в `shared`:

- `dbfilter = ^%d$`; в `conf.d` его задать нельзя, только переменной `ODPM_DBFILTER` — например `^aktta_%d$`, если имена баз начинаются с префикса проекта (тогда `acme.example.com` → база `aktta_acme`).
- `db_user` в `odoo.conf` не пишется: Odoo 16+ показывает только базы, владелец которых — роль соединения, а соединение открывается под `PGUSER`. Поэтому `PGUSER` обязателен (иначе код 14).
- Роли нужен вход в базу `postgres` (через неё Odoo перечисляет базы); odpm проверяет это при старте.
- По умолчанию `workers = 2` и `gevent_port = 8072` (порт websocket). Порядок: значения режима, затем `scenarios.cluster.odoo_conf` манифеста, затем `conf.d`. Значения из собственного `odoo.conf` проекта слабее значений режима.

### Модули: задача подготовки

Модули проекта ставит и обновляет только задача подготовки. Список передаёт платформа:

| Переменная | Значение |
|------------|----------|
| `ODPM_INIT_MODULES` | модули для установки через запятую; `all` не поддерживается (код 14). Без переменной на пустую базу ставится только `base`. |
| `ODPM_UPDATE_MODULES` | `all` или список модулей для обновления |

Имена проверяются по каталогам addons образа ещё до обращения к PostgreSQL: неизвестный модуль — код 14. В режиме `odoo` обе переменные игнорируются с предупреждением (под сервера не падает из-за переменной из общего набора), под `single` на пустой базе ставит только `base`.

Действия задачи подготовки (всё под одной блокировкой на базу):

| Состояние базы | Действие | Код |
|----------------|----------|-----|
| базы нет | — | 12 |
| заполнена частично | — | 13 |
| пустая | заполнение (нужен `ODPM_DB_ADMIN_PASSWORD`, иначе 14), установка `ODPM_INIT_MODULES`; обновление пропускается — всё и так только что установлено | 0 |
| готовая | доустановка недостающих из `ODPM_INIT_MODULES`, затем обновление `ODPM_UPDATE_MODULES`; пароль администратора не читается и не меняется | 0 |
| готовая, переменных нет | ничего | 0 |
| ошибка установки или обновления | — | 15 |
| обрыв связи с PostgreSQL, взаимная блокировка, таймаут запроса или блокировки | — | 10, повтор поможет |

- Модуль из `ODPM_UPDATE_MODULES`, который не установлен в базе, пропускается с предупреждением.
- Перед установкой и обновлением задача дожидается окончания текущей задачи cron в этой базе (не дольше `ODPM_DB_INIT_LOCK_TIMEOUT`).
- В журнале — список установленных и обновлённых модулей и время каждого шага.
- После кода 15 часть модулей может остаться установленной (Odoo фиксирует изменения после каждого модуля); незавершённые состояния Odoo сбрасывает сама. Что делать: при **создании клиента** (база была пустой) — пересоздать базу пустой и повторить задачу; при **обновлении** готовой базы — откатить из резервной копии.
- Язык и страна новой базы — из раздела `database` манифеста; демо-данные — флаг `create_demo` в `user_settings.json` окружения, где собирается образ (по умолчанию выключен). Если демо включены, новые модули тоже загрузят демо-данные.
- Список модулей хранит платформа (например в значениях экземпляра). Вывод [маркера выкатки](../reference/deploy-marker.md) (`ODPM_INIT_MODULES`, `ODPM_UPDATE_MODULES`) подходит для этого напрямую.

Рекомендуемый порядок выкатки новой версии: резервная копия → задачи подготовки по всем базам → выкатка подов. Во время обновления базы её сайт может отвечать медленно: изменение структуры таблиц ждёт окончания долгих запросов, а новые запросы встают в очередь за ним.

Таймаут задачи в Kubernetes (`activeDeadlineSeconds`) должен быть больше `ODPM_PG_WAIT_TIMEOUT` + 3 × `ODPM_DB_INIT_LOCK_TIMEOUT` (блокировка базы и два ожидания cron) + время установки и обновления — при значениях по умолчанию больше 2760 секунд плюс время работы. Иначе Kubernetes остановит задачу раньше, чем odpm вернёт код 10.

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
| `PGDATABASE` | Имя базы клиента в `single`, если в команде нет `-d`. В `shared` и в задаче подготовки не используется. | — |
| `ODPM_INSTANCE_MODE` | `single` или `shared` (см. [режимы](#режимы)). | по `-d` / `PGDATABASE` |
| `ODPM_RUN_MODE` | `odoo` — запустить сервер; `bootstrap_only` — подготовить базу и выйти. | `odoo` |
| `ODPM_INIT_MODULES` | Модули для установки задачей подготовки, через запятую. | — (только `base`) |
| `ODPM_UPDATE_MODULES` | `all` или модули для обновления задачей подготовки. | — |
| `ODPM_DBFILTER` | Замена `dbfilter` в `shared`; в `single` игнорируется. | `^%d$` |
| `ODOO_ADMIN_PASSWD` / `ODOO_ADMIN_PASSWD_FILE` | Главный пароль Odoo (менеджер баз). | случайный на каждый старт, с предупреждением в журнале |
| `ODPM_DB_ADMIN_LOGIN` / `ODPM_DB_ADMIN_LOGIN_FILE` | Логин администратора при первом заполнении базы. | логин из `user_settings.json` |
| `ODPM_DB_ADMIN_PASSWORD` / `ODPM_DB_ADMIN_PASSWORD_FILE` | Пароль администратора при первом заполнении базы. | — (обязателен, если база пустая) |
| `ODPM_PG_WAIT_TIMEOUT` | Сколько секунд ждать PostgreSQL. | `60` |
| `ODPM_DB_INIT_LOCK_TIMEOUT` | Сколько секунд ждать, пока другой под заполняет базу, и сколько ждать текущую задачу cron перед установкой или обновлением модулей. | `900` |
| `ODPM_ODOO_CONF_D` | Каталог добавочных файлов `*.conf`. | `/etc/odoo/conf.d` |
| `ODPM_RUNTIME_DIR` | Куда записать итоговый `odoo.conf` (каталог должен быть доступен на запись). | `/tmp/odpm` |

Вариант `…_FILE` читает значение из файла (например смонтированного из Secret); если заданы оба, побеждает сама переменная.

## Что происходит при старте пода

1. Определяются режимы и имя базы (см. [режимы](#режимы)); проверяются версия Odoo для `shared` и имена модулей. Все ошибки настройки (код 14) выявляются на этом шаге, до обращения к PostgreSQL. Операции, вшитые в образ при сборке (`--db-restore`, `--db-drop`, `--sql-execute` и т. п.), **не выполняются** — в журнале предупреждение.
2. На `odoo.conf` из образа накладываются значения режима, затем файлы `conf.d/*.conf` по порядку имён. Ключи, которыми управляет odpm (`db_*`, `dbfilter`, `list_db`, `db_system`, `admin_passwd`, `addons_path`, `data_dir`, `http_port`), в `conf.d` запрещены. Одна строка журнала показывает режимы, базу, порт websocket, источники `PG*` и итоговые параметры; пароли скрыты.
3. Ожидание PostgreSQL и проверка входа. В `single` — **только в базу клиента**, служебная база `postgres` не нужна. В `shared` — в `postgres` (у задачи подготовки ещё и в базу клиента). При ошибке в сообщении указано, откуда взято каждое значение (поле conf, `PG*` или значение по умолчанию).
4. В `shared` с режимом `odoo` базы клиентов не трогаются — сразу шаг 5. Иначе под берёт блокировку на базу клиента и определяет её состояние:

   | Состояние | Признак | Действие |
   |-----------|---------|----------|
   | Пустая | нет таблиц | заполняется на месте (модуль `base`, язык, администратор) без `CREATE DATABASE` |
   | Готовая | модуль `base` установлен | ничего не меняется |
   | Частичная | есть таблицы, но `base` не установлен | под останавливается с кодом 13 |

   Задача подготовки после этого ставит и обновляет модули (см. [модули](#модули-задача-подготовки)) и выходит с кодом 0.
5. Запускается Odoo с итоговым `odoo.conf` (в `single` — с `-d <база>`). Odoo становится главным процессом контейнера и сам корректно завершается по `SIGTERM`.

## Коды выхода

| Код | Причина | Что делать |
|-----|---------|------------|
| 1 | непредвиденная ошибка, в том числе у PostgreSQL кончилось место на диске | смотреть журнал; повтор сам по себе не поможет |
| 10 | PostgreSQL недоступен за `ODPM_PG_WAIT_TIMEOUT`, не дождались блокировки заполнения или задачи cron, обрыв связи / взаимная блокировка / таймаут запроса во время установки модулей | проверить адрес и сеть; перезапуск поможет |
| 11 | ошибка входа: неверный пароль, нет роли, запрет в `pg_hba.conf`, нет права входа в базу (в `shared` — в `postgres`) | проверить Secret и права роли |
| 12 | базы клиента нет (в `shared` — нет служебной базы `postgres`) | создать базу до старта пода |
| 13 | база заполнена частично (в том числе после неудачного заполнения) | восстановить из копии или пересоздать пустой |
| 14 | неверная настройка пода: неизвестный режим, нет имени базы, `-d` в `shared`, `shared` на Odoo ниже 16, нет `PGUSER` в `shared`, неизвестный модуль, нет пароля администратора для пустой базы, запрещённый ключ в `conf.d`, нечисловой таймаут | исправить настройку; перезапуск не поможет |
| 15 | установка или обновление модулей не завершились | при создании клиента — пересоздать пустую базу и повторить; при обновлении — откатить из копии |

Коды 11 и 12 определяются по тексту ошибки PostgreSQL, если у неё нет кода `SQLSTATE` (у ошибок подключения его обычно нет), поэтому сервер PostgreSQL должен отвечать по-английски: `lc_messages = C`.

## Требования к кластеру

- Владелец базы клиента — учётная запись клиента (в PostgreSQL 15 и выше от этого зависят права на схему `public`).
- Расширения `pg_trgm` и `unaccent` лучше создать заранее; без них Odoo только предупреждает.
- **Odoo 20 и новее:** вход в базу `postgres` не нужен — odpm указывает Odoo служебной базой саму базу клиента (`db_system`).
- **Odoo 19 и старше:** сам Odoo при старте с `-d` и для фоновых заданий подключается к базе `postgres`, поэтому у учётной записи должно остаться право `CONNECT` на неё (в PostgreSQL оно выдано всем по умолчанию). Проверки odpm в `single` базу `postgres` не используют.
- **`shared`:** роли нужно право входа в `postgres` на любой версии Odoo — через неё Odoo перечисляет базы роли; odpm проверяет его при старте (код 11).
- `lc_messages = C` на сервере PostgreSQL (см. [коды выхода](#коды-выхода)).
- Каталог данных Odoo (`/home/odoo/.local/share/Odoo`, хранилище вложений) — на постоянном томе, если вложения хранятся в файлах.
- Запись нужна в `/tmp` (там `ODPM_RUNTIME_DIR`); корневую файловую систему можно сделать только для чтения, если `/tmp` и каталог данных — отдельные тома.

### Почему `dbfilter` пустой в `single`

Под `single` обслуживает ровно одну базу, переданную через `-d`. Непустой `dbfilter` (например `^%d$`) заставляет Odoo перечислять базы через подключение к `postgres` — у учётной записи клиента такого права может не быть, и сайт перестаёт открываться.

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

## Пример Deployment для `shared`

Один экземпляр на все базы роли проекта: без `-d` и `PGDATABASE`, порт websocket 8072, маршрут `/websocket` во входе в кластер (Ingress) ведёт на него. Проверки живости и готовности — по `/web/health`: маршрут не требует базы (`auth='none'`), в отличие от адреса клиента.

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
            # - {name: ODPM_DBFILTER, value: '^aktta_%d$'}   # базы с префиксом проекта
          readinessProbe:
            httpGet: {path: /web/health, port: 8069}
          livenessProbe:
            httpGet: {path: /web/health, port: 8069}
            periodSeconds: 30
          volumeMounts:
            - {name: secrets, mountPath: /run/secrets/odoo, readOnly: true}
            - {name: conf-d, mountPath: /etc/odoo/conf.d, readOnly: true}   # например workers = 4
            - {name: filestore, mountPath: /home/odoo/.local/share/Odoo}
            - {name: tmp, mountPath: /tmp}
      volumes:
        - {name: secrets, secret: {secretName: project-odoo}}
        - {name: conf-d, configMap: {name: project-odoo-conf}}
        - {name: filestore, persistentVolumeClaim: {claimName: project-filestore}}
        - {name: tmp, emptyDir: {}}
```

## Примеры задачи подготовки

Создание клиента (база `acme` уже создана платформой пустой):

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: acme-bootstrap
spec:
  backoffLimit: 0
  activeDeadlineSeconds: 3600   # > ODPM_PG_WAIT_TIMEOUT + 3 × ODPM_DB_INIT_LOCK_TIMEOUT + работа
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

Обновление при выкатке новой версии — та же задача с `ODPM_UPDATE_MODULES` (`all` или список) вместо пароля администратора; на готовой базе он не нужен. Путь к `odoo-bin` берите из `CMD` своего образа.

См. также: [сценарий `ci`](ci.md), [масштабирование](scaling.md), [odoo.conf](../reference/odoo-conf.md), [переменные `.env`](../reference/env-dotenv.md).
