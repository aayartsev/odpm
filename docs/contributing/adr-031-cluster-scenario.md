# ADR-031: Сценарий `cluster` — образ без паролей для пода на клиента

## Status

Accepted (4.8-dev track).

## Context

Соседняя платформа запускает Odoo в Kubernetes: один под — один клиент со своей базой PostgreSQL, которую заранее создаёт платформа. Учётная запись клиента не имеет `CREATEDB` и может не иметь `CONNECT` на базу `postgres`. Правило платформы: **в собранном образе нет ни одного пароля**, всё секретное приходит переменными окружения или файлами из Secret.

Сценарий `server` монтирует исходники с хоста и поднимает свой PostgreSQL — менять его смысл нельзя, на нём работают существующие серверы. Сценарий `ci` уже собирает самодостаточный образ по слоям (ADR-027), но запекает пароли (`config.json`, `secrets.json` — ADR-002) и при старте ходит в `postgres`, а Odoo сам пытается `CREATE DATABASE`.

## Decision

1. **Отдельный сценарий `cluster`.** Сборка как в `ci`: `IMAGE_SCENARIOS = {ci, cluster}`, `ScenarioPolicy.builds_image()`, базовый профиль `ci`, окружение Python в образе, тот же список разрешённых команд (ADR-017). Имя образа по умолчанию `…-cluster:latest`; отпечаток слоя app включает сценарий, чтобы `ci` и `cluster` не делили кэш.
2. **В образе нет паролей.** `ContainerConfig.strip_baked_secrets()` очищает пароль базы, главный пароль и пароль администратора; `admin_passwd` не пишется в `odoo.conf`; `secrets.json` не копируется. После записи контекста сборки — поиск известных значений секретов (источник секретов, ключи `.env` с PASS/SECRET/TOKEN, пароли из `user_settings.json`; короче 8 символов и значения по умолчанию игнорируются) → `ConfigError`.
3. **`odoo.conf` кластера.** Значения по умолчанию (`http_interface=0.0.0.0`, `proxy_mode`, `db_maxconn=8`, журнал в stdout, `test_enable=False`) накладываются до манифеста; после манифеста принудительно пустые `db_*` и `dbfilter`, `list_db=False`. Закрытые ключи `cluster`: global + `db_*` + `list_db` + `dbfilter` + `db_system` (`dev_project/odoo_conf_keys.py`, без зависимостей пакета `manifest`, чтобы импортироваться в контейнере).
4. **Старт пода** (`run_odoo` → `cluster_runtime.prepare_cluster_start`):
   - операции, вшитые в образ (`db_restore`, `db_drop`, `sql_execute`, …), не выполняются — предупреждение; `run_mode` всегда `odoo`;
   - имя базы: `-d`, иначе `PGDATABASE` (добавляется `-d`), иначе код 14;
   - `conf.d/*.conf` по порядку имён; закрытый ключ → код 14; итоговые параметры в журнал с маскировкой паролей;
   - пустые `db_*` не пишутся в итоговый файл (Odoo и `libpq` читают `PG*`); на Odoo 20+ `db_system = <база клиента>`, потому что Odoo 20 подключается к `db_system` при старте с `-d`, для cron и шины;
   - итоговый файл — `ODPM_RUNTIME_DIR/odoo.conf`, `-c` в команде заменяется или добавляется.
5. **Подключение.** Значения: поле conf → `PG*` → по умолчанию; источник каждого — в тексте ошибки. В `cluster` проверяется только база клиента, без `allow_missing`. Для хоста-сокета (`/…`) TCP-ожидание пропускается.
6. **Три состояния базы под блокировкой.** `pg_try_advisory_lock(hashtext('odpm-db-init:'+db))` на отдельном подключении к базе клиента, опрос каждые 2 с до `ODPM_DB_INIT_LOCK_TIMEOUT` (900). Пустая → `_initialize_db` на месте (Odoo 20: `modules.db`, иначе `service.db` с параметрами по сигнатуре) → повторная проверка; готовая → ничего; частичная или не дошедшая до готовой после заполнения → код 13. `CREATE DATABASE` не вызывается.
7. **Секреты пода.** `ODOO_ADMIN_PASSWD[_FILE]` (иначе случайный на процесс), `ODPM_DB_ADMIN_LOGIN[_FILE]`, `ODPM_DB_ADMIN_PASSWORD[_FILE]` (обязателен для пустой базы, иначе код 14).
8. **Коды выхода:** 10 — PostgreSQL недоступен / таймаут блокировки; 11 — ошибка входа; 12 — нет базы; 13 — частичная база; 14 — неверная настройка. Коды 10–12 ожидания PostgreSQL действуют во всех сценариях.
9. **Запуск.** В слой app `cluster` добавляется `CMD` (`python3 -m dev_project.inside_docker_app.run_odoo -- <odoo-bin>`); `run_odoo` делает `execv`, Odoo — PID 1 и сам обрабатывает `SIGTERM`.

## Consequences

- Платформа получает образ, который стартует без скриптов-обёрток; несколько подов одного клиента безопасно стартуют одновременно.
- `dbfilter` всегда пустой: с непустым Odoo перечисляет базы через `postgres`.
- На Odoo 19 и старше сам Odoo при старте с `-d` и для фоновых заданий ходит в `postgres` — учётной записи нужен `CONNECT` на неё; проверки odpm `postgres` не используют.
- Изменение кодов выхода ожидания PostgreSQL видно и в `developer` / `server` / `ci` (раньше 1).

## Что не делаем

- Свой маршрут проверки живости для Odoo ниже 16 (`/web/health` есть с 16).
- Удаление `sudo` из базового образа; закрывается `allowPrivilegeEscalation: false`.
- `odpm up` в `cluster` на машине разработчика.
- Обход подключения Odoo < 20 к `postgres` (подмена кода Odoo).

## References

- [docs/scenarios/cluster.md](../scenarios/cluster.md)
- [ADR-002](adr-002-ci-secrets-bake.md), [ADR-017](adr-017-ci-prepare-only-policy.md), [ADR-022](adr-022-odoo-conf-scenario-frozen.md), [ADR-027](adr-027-layered-ci-images.md)
