# Файл конфигурации Odoo (odoo.conf)

## Где лежит

В **корне каталога odpm-проекта** файл **`{platform_name}.conf`**. Для стандартной платформы это обычно **`odoo.conf`**. Имя зависит от поля `platform_name` в `odpm.json`.

## Зачем файл на диске, если Odoo в контейнере

Разработчик или администратор **редактирует конфигурацию привычным способом** — текстовым файлом в каталоге проекта. odpm **не требует** заходить в контейнер, чтобы поменять, например, `proxy_mode` или уровень журналирования.

При каждой подготовке окружения odpm:

1. **Читает** ваш файл с диска.
2. **Накладывает** переопределения из `odoo_conf` в `odpm.json` (если заданы) — manifest **сильнее** диска.
3. **Подставляет** параметры подключения к базе из служебной конфигурации.
4. **Пересчитывает** пути к дополнениям (`addons_path`) и каталог данных (`data_dir`) так, как их видит процесс **внутри контейнера** (они отличаются от путей на хосте).
5. Записывает результат в служебный JSON (`.odpm/runtime/config.json`).
6. При старте контейнера точка входа **создаёт** конфигурационный файл **внутри** контейнера и передаёт Odoo параметр `-c` с этим путём.

То есть файл в каталоге проекта — **ваш интерфейс настройки**; в контейнер попадает **согласованная** версия с правильными путями.

## Что можно править вручную

Параметры из документации Odoo: `proxy_mode`, `dbfilter`, `log_level`, число воркеров и т.д. Дополнительные **секции INI** для модулей (`[redis_server]`, `[s3_server]`, …) можно задать в manifest `odoo_conf` рядом с `options` — см. [поля odpm.json](odpm-json.md#блок-odoo_conf-переопределения-odoo).

На сервере, доступном из интернета, обычно настраивают **`proxy_mode`** и **`dbfilter`** вместе с обратным прокси (nginx). Для CI/preview те же ключи можно задать в **`odoo_conf`** в `odpm.json`.

## Приоритет источников

```text
odpm-managed (addons_path, data_dir)  ← всегда сильнее всего
    ↑
manifest odoo_conf.options            ← перекрывает диск
    ↑
odoo.conf на диске                    ← локальные значения по умолчанию
```

## Что odpm перезапишет при подготовке

- **`addons_path`** — полный список путей к дополнениям внутри контейнера;
- **`data_dir`** — каталог данных Odoo внутри контейнера;
- **`db_host`** — по умолчанию синхронизируется с **физическим** именем postgres-сервиса из `.env` (`POSTGRES_SERVICE_NAME` или `{prefix}db` при `ODPM_COMPOSE_PREFIX`);
- маркеры базы в шаблоне — реальные значения из runtime;
- **`admin_passwd`** — в контейнере из `db_manager_password` (не из manifest).

### Двухслойная frozen policy (ADR-022)

В manifest `odoo_conf.options` действует сценарий-зависимая политика:

| Слой | Ключи | Где запрещены |
|------|--------|----------------|
| **Global** | `addons_path`, `data_dir`, `admin_passwd`, `http_port` | во всех сценариях |
| **Scenario** | `db_host`, `db_port`, `db_user`, `db_password` | в `developer`, `server` и `cluster`; **разрешены** в effective slice `ci` |
| **Cluster** | `list_db`, `dbfilter`, `db_system` | в `scenarios.cluster` и в `conf.d` пода (ADR-031) |

`odpm manifest validate` / `load_manifest` при нарушении показывают **полный** список ключей для текущего сценария. Отдельного блока и флага `external` нет: наличие любого `db_*` в effective `ci` — derived-сигнал для runtime.

Если в `scenarios.ci.odoo_conf.options` заданы `db_*` (внешняя БД), шаг **`template.odoo_conf`** не regen из‑за `db_host_mismatch` с compose-сервисом, и plan не показывает ложный drift **`db_host_mismatch`**. Compose-сервис `db` odpm **не** удаляет автоматически. Host `ensure_app_role` / `odpm database` по-прежнему таргетируют compose postgres. См. [ADR-022](https://github.com/aayartsev/odpm/blob/4.7.0-dev/docs/contributing/adr-022-odoo-conf-scenario-frozen.md).

Если `db_host` на диске не совпадает с ожидаемым именем postgres-сервиса **и** CI override не активен, шаг **`template.odoo_conf`** пересоздаёт конфиг; в `odpm plan` появится drift **`db_host_mismatch`**. См. [состояние PostgreSQL](database-state.md).

## Когда файл пересоздаётся целиком

Если файл отсутствует, повреждён или в нём не заполнены обязательные параметры базы — odpm создаст шаблон заново.

После правок, влияющих на пути или состав дополнений: `odpm --skip-start` и перезапуск контейнеров.

## Сценарий сборки образа (`ci`)

Та же логика конфигурации **встраивается в образ** при `odpm image app ensure` / `odpm build`: секция `options` (слияние диск → манифест, в т.ч. `db_*` с раскрытыми секретами) попадает в runtime-конфиг образа через `generate_odoo_conf_docker_data` в контексте сборки, без шага `template.odoo_conf`.

## Сценарий кластера (`cluster`)

В образ `cluster` пароли не попадают: `db_*` пустые (под берёт подключение из `PGHOST` / `PGPORT` / `PGUSER` / `PGPASSWORD`), `admin_passwd` не записывается. Значения сборки:

| Параметр | Значение | Можно переопределить |
|----------|----------|----------------------|
| `db_host`, `db_port`, `db_user`, `db_password` | пусто | нет |
| `dbfilter` | пусто | нет |
| `list_db` | `False` | нет |
| `http_interface` | `0.0.0.0` | да |
| `proxy_mode` | `True` | да |
| `db_maxconn` | `8` | да |
| `logfile` | пусто (журнал в stdout) | да |
| `test_enable` | `False` | да |

Переопределять — в `scenarios.cluster.odoo_conf.options` манифеста или файлами `conf.d` пода. При старте пода odpm пишет итоговый файл в `ODPM_RUNTIME_DIR` (по умолчанию `/tmp/odpm/odoo.conf`) и на Odoo 20+ задаёт `db_system` равным базе клиента. Подробнее: [сценарий cluster](../scenarios/cluster.md).
