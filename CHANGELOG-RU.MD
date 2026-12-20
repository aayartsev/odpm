# История изменений

Здесь описаны значимые изменения **odpm** (Odoo Developer Project Manager) — инструмента, который по описанию проекта в файле `odpm.json` разворачивает окружение для разработки на платформе Odoo: клонирует исходники, собирает Docker-образ, поднимает PostgreSQL и Odoo, настраивает отладчик в VS Code.

Формат ориентирован на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), но текст написан развёрнуто — для тех, кто не следил за внутренней историей репозитория.

---

## [Unreleased]

### Добавлено

- **Сценарий `cluster` для Kubernetes: один под на клиента (ADR-031)** — `ODPM_SCENARIO=cluster` собирает тот же многослойный образ, что `ci` (те же разрешённые команды, имя по умолчанию `…-cluster:latest`), но в образе нет ни одного пароля: пароль базы, главный пароль Odoo и пароль администратора убираются, `secrets.json` не запекается, а если известное значение секрета найдено в контексте сборки, сборка останавливается. При старте пода odpm берёт подключение из `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD` и имя базы из `PGDATABASE`, проверяет только базу клиента (без входа в `postgres`), пустую базу заполняет на месте без `CREATE DATABASE` под блокировкой (несколько подов могут стартовать одновременно), частично заполненную базу отвергает, секреты читает из `ODOO_ADMIN_PASSWD[_FILE]` / `ODPM_DB_ADMIN_LOGIN[_FILE]` / `ODPM_DB_ADMIN_PASSWORD[_FILE]`, накладывает `/etc/odoo/conf.d/*.conf`, пишет итоговый `odoo.conf` в `/tmp/odpm` и запускает Odoo главным процессом контейнера (корректное завершение по `SIGTERM`). `odoo.conf` кластера: пустые `db_*` и `dbfilter`, `list_db = False`, `http_interface = 0.0.0.0`, `proxy_mode = True`, `db_maxconn = 8`, журнал в stdout; на Odoo 20+ `db_system` указывает на базу клиента. Коды выхода: 10 — PostgreSQL недоступен или не дождались блокировки, 11 — ошибка входа, 12 — нет базы клиента, 13 — база заполнена частично, 14 — неверная настройка пода. Документация: `scenarios/cluster.md`, `odoo-conf`, `env-dotenv`, `cli`, ADR-031. Тесты: `test_cluster_scenario`, по флагу `tests.integration.test_cluster_postgres`.
- **Режимы экземпляра `shared` / `single` и задача подготовки `bootstrap_only` в сценарии `cluster` (ADR-031)** — при `ODPM_INSTANCE_MODE=shared` один экземпляр Odoo (16 и новее) обслуживает все базы клиентов роли проекта: без `-d`, `dbfilter = ^%d$` (заменить можно только переменной `ODPM_DBFILTER`), без `db_user` в `odoo.conf`, при старте проверяется вход в `postgres`, `workers = 2` и `gevent_port = 8072`, если их не задали манифест или `conf.d` (при сборке ключи `options` из манифеста записываются в новое необязательное поле конфигурации контейнера `odoo_conf_manifest_keys`). `single` — прежний режим «один под на клиента». Без переменной режим выбирается по `-d` / `PGDATABASE`, с предупреждением. `ODPM_RUN_MODE=bootstrap_only` готовит базу из `-d` и выходит, не запуская сервер: инициализирует пустую базу, доустанавливает `ODPM_INIT_MODULES`, обновляет `ODPM_UPDATE_MODULES` (`all` или список) через `ir.module.module` под блокировкой инициализации и дожидается окончания задач cron (`ODPM_DB_INIT_LOCK_TIMEOUT`). Имена модулей проверяются по каталогам addons образа ещё до обращения к PostgreSQL. Новый код выхода 15 — установка или обновление не завершились; ошибка PostgreSQL во время них даёт код 10, нехватка места на диске — код 1. Одна строка журнала при старте показывает режимы, источники `PG*`, порт websocket и параметры с маскировкой; в своём журнале odpm прячет пароли, в том числе в трассировках. Документация: `scenarios/cluster.md`, `scenarios/scaling.md`, `deploy-marker`, ADR-031, `contributing/tests.md`. Тесты: `test_cluster_modes`, `test_cluster_scenario`, по флагу `tests.integration.test_cluster_postgres`.

### Изменено

- **Отказ в праве входа в базу — код 11 во всех сценариях** — `permission denied for database` (сначала по `SQLSTATE 42501`, затем по тексту) при ожидании PostgreSQL в контейнере теперь считается ошибкой входа с кодом 11, а не 1. Тесты: `test_cluster_modes`.

- **Коды выхода ожидания PostgreSQL в контейнере во всех сценариях** — если PostgreSQL не поднялся вовремя, код 10; при ошибке входа — 11; если нужной базы нет — 12 (раньше во всех случаях 1). Тесты: `test_postgres_waiter`, `test_container_bootstrap`.

- **Слой app без `RUN mkdir /run/odpm`** — в `dockerfile_app` каталог появляется при `COPY …/config.json` с `--chown` (без `RUN` от root), чтобы kaniko на miss app не делал дорогие полные снимки ФС вокруг mkdir. Монолитный `dockerfile_ci` без изменений. Документация: ADR-027, `scenarios/ci.md`. Тесты: `test_bake_venv_e2e`.
- **Проверка исходников на изменения по блокам входов слоёв (ADR-027)** — в сценарии `ci` при `prepare --stop-after sources` / prepare внутри `image … ensure` odpm сравнивает отпечатки и наличие образов до создания дерева Odoo (`sources_change_check`): hit platform → noop `git.materialize_platform`; hash `requirements.txt` для venv с диска или из bare (`git show`); hit/нет deps → noop materialize deps; checkout и ссылки в addons Odoo без дерева пропускаются. При сбое анализа — полное materialize; принудительно: `ODPM_FORCE_FULL_SOURCES=1`. Документация: ADR-027, `scenarios/ci.md`, `prepare-zones.md`. Тесты: `test_source_plan`.
- **Этапные логи при miss слоя** — после `miss — building` в логе видны фазы: родительский base (для platform), сброс/копирование контекста, старт и конец сборки с длительностью в секундах — длинное копирование на NFS не выглядит как зависание. Hit без лишнего шума. Документация: `scenarios/ci.md`. Тесты: `test_image_layers`.
- **Ломающее: отдельный слой CI `venv` и тонкие контексты сборки (ADR-027)** — цепочка `base → platform → venv → [deps] → app` (`lint` по-прежнему от platform). В platform больше нет `bake_venv`; нужен `odpm image venv ensure` (или `odpm build`). Смена pip/lock даёт miss слоя `venv` без пересборки дерева Odoo. При miss в контекст копируются только нужные деревья (`.odpm/*-build-context`). Старые теги `cache-platform-*` с запечённым venv внутри не годятся как родитель deps/app. Документация: ADR-027, `scenarios/ci.md`, `cli.md`. Тесты: `test_image_layers`, `test_cli_image`, `test_bake_venv_e2e`.

### Исправлено

- **Откат uv→pip работает в окружении от `uv venv`; `uv` в шаблонах образов ограничен версией ниже 0.13** — `uv venv` создаёт окружение без `pip`, поэтому откат при ошибке распаковки падал с `No module named pip`. Перед откатом odpm проверяет `import pip` в окружении и при отсутствии ставит его через `python -m ensurepip --upgrade`, затем через `uv pip install pip`. В шаблонах образов (`debian_12`/`debian_13`: обычный, `_full`, `_medium`, `_ci`) стоит `'uv>=0.5,<0.13'`: `uv` 0.13 и 0.14 не распаковывают `PyPDF2==1.26.0` (`Invalid tar identity`), а 0.12 — распаковывает; чтобы ограничение вступило в силу, пересоберите образ (хеш базового слоя изменится). `_clear_uv_download_cache` теперь чистит каталоги кэша `uv` по префиксу (`sdists-v11`, `wheels-v8`, `simple-v28`, `builds-v0`, …), а не по устаревшим именам `*-v0`, поэтому сетевой повтор действительно идёт с чистого кэша. Тесты: `test_bake_venv`.
- **`bake_venv`: при ошибке распаковки uv → один раз pip** — если `uv pip install` падает на extract (`Invalid tar` / `Failed to extract`), odpm **один раз** повторяет ту же установку через `python -m pip` (без трёх бессмысленных ретраев uv на extract). `ODPM_VENV_INSTALLER=auto|uv|pip` выбирает установщик (`uv` требует бинарь). Локальные `--find-links` / `UV_FIND_LINKS` — ускоритель, не замена. Документация: `env-dotenv`. Тесты: `test_bake_venv`.
- **RPM/DEB объявляют `typing_extensions`** — в метаданных хостового пакета уже было `typing_extensions>=4.0` (`pyproject.toml`); сборка Fedora RPM падала с `python3dist(typing-extensions) >= 4 is needed`. В spec/`debian/control`/образ CI релиза добавлен `python3-typing-extensions`; в install-доках полный список Depends. Исправлены дни недели в RPM `%changelog` (предупреждения `bogus date`).
- **Ensure базового образа: наличие в registry ∧ штамп (завод bake)** — для Kaniko одного локального `.odpm/base_image_identity.json` недостаточно. Пропуск только если образ есть (`crane digest` / docker inspect) и поля штампа совпали; нет штампа или уехал digest → пересборка. В штампе может храниться `digest` (в сравнение полей не входит). В отпечаток platform входит `base_digest`; `ensure_platform` сначала обеспечивает базу. `bake_venv` повторяет установку (чистит кэш uv). `ODPM_KANIKO_EXECUTOR_EXTRA_FLAGS` работают и в `docker-run`. В medium Dockerfile установка `uv` с `pip -v` (один ожидаемый rebuild базы после апгрейда). Документация: ADR-016/019/027, `env-dotenv`, `scenarios/ci`. Тесты: `test_project_env_modules`, `test_image_layers`, `test_bake_venv`, `test_ci_image_build_backends`.
- **Установка IDE stubs для старых major Odoo** — требование в формате `{odooN-stubs|odoo-stubs} @ git+…@X.0` по имени из setup.py ветки (и pip, и разбор extras lock через `Requirement`). Голые `git+` в `managed_distribution_names` пропускаются. Тесты: `test_ide_stubs_requirements`, `test_extras_sync`.
- **Bootstrap venv для Odoo 11: `setuptools==57.5.0`** — для Python 3.7/3.8 больше не ставим `setuptools==59.6.0` (с 58 убран `use_2to3`), из‑за чего падал `pip install -r` на пакетах Odoo 11 вроде `feedparser==5.2.1` / `suds-jurko`. Тесты: `test_host_config`.
- **typing на Python 3.7 в контейнерах Odoo 11** — смонтированный `dev_project` импортирует `Literal`/`Protocol`/`TypedDict` из `typing` (с 3.8). При старте пакета недостающие символы копируются из `typing_extensions`; в образ Debian 11 пакет ставится явно. Модули на пути импорта контейнера с аннотациями `X | Y` также должны иметь `from __future__ import annotations` (иначе на 3.7 при импорте `TypeError`, как в `postgres_waiter`). На хосте по-прежнему Python ≥ 3.10. Тесты: `test_typing_backports`, `test_py37_container_annotations`.
- **Debian 11: apt через `archive.debian.org`** — после окончания LTS у bullseye живые зеркала ещё отдают индексы, а многие `.deb` из `bullseye-security` уже 404. Версии из `DEBIAN_APT_ARCHIVE_VERSIONS` (сейчас `11`) при сборке Dockerfile получают `RUN` из шаблона `apt_archive_sources_setup.dockerfile`, который переводит источники apt на архив Debian и отключает проверку срока `Release`. Следующий EOL-релиз добавлять в эту константу осознанно. Документация: ADR-016, ADR-019. Тесты: `test_apt_archive`, `test_dockerfile_profiles`.
- **Устойчивый `apt-get install sudo` в base Dockerfile** — во всех `debian_*dockerfile*` установка `sudo` с `--fix-missing` и двумя повторами после `apt-get clean` / очистки lists (без shell-цикла с `$i`: в Docker `$$` ломал проверку). Документация: ADR-016, ADR-019. Тесты: `test_dockerfile_profiles`.
- **Монтаж git-зависимостей после разделения зон prepare** — `project.map_folders` снова проверяет локальный клон (`build_project` при `skip_materialize`) перед добавлением тома и пути в `addons_path`. После `7b5a0fc1` свежий link всегда имел `is_cloned=False`, и уже склонированные seed-URL (в т.ч. при `use_oca_dependencies: false`) выпадали из `docker-compose.yml`. Документация: `prepare-zones.md`. Тесты: `test_project_env_links`, `test_volume_mapper`.
- **`uv` + древний sdist `PyPDF2==1.26.0`** — Odoo 17 на Python ≤3.10 тянет sdist без ustar-магии; `uv` падает с `Invalid tar file` / нулями в начале архива (при этом `curl`/`pip` тот же файл ставят нормально). `bake_venv` добавляет `--find-links` на `{home}/.cache/wheels` (и пути из `UV_FIND_LINKS`, если заданы вручную), только если каталог существует и в нём есть `.whl` — в compose переменную не пишем: иначе `uv` падает, когда каталога ещё нет. Нужен wheel (например `pip wheel` из того же tarball). Тесты: `test_bake_venv`.
- **`build_spec_from_config` читает поля ContainerConfig** — пересоздание fresh venv в контейнере больше не обращается к хостовым `docker_layout` / `project_settings` (AttributeError ломал golden-path compose up). Тесты: `test_bake_venv`.
- **Группа `messagebus` во всех base Dockerfile** — перед `apt-get install sudo` во всех `debian_*_dockerfile*` (не только ci/debian 13) создаётся группа `messagebus`, если её нет: иначе kaniko `direct` падает на host `statoverride` (`unknown system group 'messagebus'`). Документация: ADR-019. Тесты: `test_dockerfile_profiles`.
- **`image … ensure` синхронизирует корневой Dockerfile** — в узкий prepare (`IMAGE_ENSURE_STEP_IDS`) добавлены `template.dockerfile` и `template.dockerignore`, иначе layers/kaniko не вызывали регенерацию и собирали протухший корень при уже обновлённом `.odpm/`. `template.odoo_conf` по-прежнему вне списка. Документация: ADR-027, `prepare-zones.md`. Тесты: `test_cli_image`.
- **Корневой Dockerfile после смены шаблона в `.odpm/`** — шаг `template.dockerfile` снова генерирует корень, если файл на диске не совпадает с отрендеренным шаблоном (раньше при живых маркерах и совпавшем `base_image_identity` оставался noop — типично на общем PVC после апгрейда odpm). Документация: ADR-007. Тесты: `test_project_env_modules`.
- **Noninteractive apt в base Dockerfile** — во всех шаблонах `debian_*_dockerfile*` добавлены `DEBIAN_FRONTEND=noninteractive` и `force-confdef`/`force-confold` для `apt-get`, чтобы kaniko `direct` не зависал на вопросе conffile (типично `/etc/sudo.conf` с хоста) без TTY. Документация: ADR-016, ADR-019. Тесты: `test_dockerfile_profiles`.
- **Застрявшая регистрация worktree на общем томе** — если каталог `worktrees/<tenant>/…` пропал, а в bare запись ещё есть (`missing but already registered`), `odpm prepare` / materialize делает `git worktree prune` и при необходимости повторный `worktree add --force`, вместо падения. Документация: ADR-028. Тесты: `test_git_worktree`.

### Изменено

- **Посев bare с classic; дата платформы до worktree** — при `ODPM_GIT_WORKTREE` / `--git-worktree` подходящий обычный clone под `ODOO_PROJECTS_DIR` может засеять `mirrors/` без сети к origin; `odoo_build_date` платформы резолвится в bare до первого worktree тенанта (без промежуточного tip). `--no-git-update` по-прежнему без origin, но посев с диска разрешён. Те же id шагов prepare. Документация: ADR-028, `prepare-zones.md`, `project-layout.md`. Тесты: `test_git_worktree`.
- **Узкий fetch bare-зеркала в режиме worktree** — при `ODPM_GIT_WORKTREE` / `--git-worktree` общее зеркало под `ODOO_PROJECTS_DIR/mirrors/` тянет только нужный commit или кончик ветки (глубина 1), без синхронизации всех веток и тегов. Углубление истории по-прежнему только для `odoo_build_date`. Флаги команд и выбор SHA для worktree не менялись. Документация: ADR-028, `project-layout.md`. Тесты: `test_git_worktree`.

- **Уход от Config, кампания H: AssembledProject вместо публичного Config** — класс сборщика переименован в `AssembledProject`; пакет больше не реэкспортирует `Config`; фасады git/symlink/nested/odoo.conf-docker только на ручке; гейт `tests/test_no_public_config.py`. Поведение команд для пользователя не изменилось. Документация: ADR-003, ADR-030, `config-zones.md`.
- **Уход от Config, кампания G: ручка без публичного `.config`** — снимок только как приватное `_assembled`; сборка портов и `host_ctx` — фабрики в `config/assembly.py`; с `host/` сняты `ports_from_config` и `HostProjectContext.from_config`; у `config.state` нет runtime-импорта `host`. Поведение команд для пользователя не изменилось. Документация: ADR-003, ADR-030, `config-zones.md`.
- **Уход от Config, кампания F: image/git/manifest/capabilities/runtime без голого Config** — слои образа, исходники сервисов, менеджер lock, host-команды manifest, `SystemCheckPolicy.from_bootstrap`, возможности Docker и Compose runtime backend берут ручку / `host_ctx`. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Уход от Config, кампания E: plan/preview и runtime payload без голого Config** — API превью плана берут ручку / `host_ctx`; кэш runtime-превью на ручке (хелпер `runtime_preview_cache_config` снят); запись runtime JSON снаружи `config/` — через accessors ручки. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Уход от Config, кампания D: низ БД на BootstrapHandle** — probe / compose_exec / postgres_admin / adopt / `collect_database_state` / `database pull` принимают ручку вместо голого хостового Config. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Уход от Config, кампания C: symlinks и compose без голого Config** — менеджер ссылок и публичные входы compose (runtime / сборщик сервиса / генератор / документ) берут контекст хоста или ручку (capabilities Docker пока на Config). Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Уход от Config, кампания B: accessors ручки для git/symlink/workspace** — вызыватели в окружении проекта идут через обёртки ручки (git-link / symlink / nested / данные odoo.conf для docker и поля workspace); публичные методы Config пока остаются. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Уход от Config, кампания A: хвосты окружения проекта читают через host_ctx** — Templates, BaseImage (+ identity), IDE/отладка/пути анализа берут перечисленные срезы с `env.host_ctx`; `pd_manager` — через `env.bootstrap.pd_manager`. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Материализация зависимостей от BootstrapHandle; Links / VolumeMapper / CI bake читают через host_ctx** — `DependencyMaterializer` принимает ручку; Links / VolumeMapper / CI bake берут пути и срезы настроек с `env.host_ctx` (git-объекты и API Config — через `env.bootstrap.config`); слоистая сборка CI — `host_ctx.arguments`. Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **API БД / module-diff от BootstrapHandle; сервисы окружения проекта без публичного `.config`** — статус / роль / adopt / blocking-drift и `compute_module_diff_for_handle` принимают ручку; `detect_database_drift_for_config` удалён. У одиннадцати сервисов `project_env` нет публичного `.config` (сырой снимок только внутри методов через `env.bootstrap.config`). Поведение команд для пользователя не изменилось. Документация: ADR-003, `config-zones.md`.
- **Оркестратор без голого Config** — у `OdpmPipeline` больше нет публичного `.config`; координатор запуска берёт `RuntimePorts`, проверка системы — `BootstrapHandle`, host-команды `database` / `manifest` / `modules` / `run` — `PipelinePorts`. Поведение команд для пользователя не изменилось. Документация: ADR-003, `cli-architecture.md`, `config-zones.md`.
- **Явные срезы Config и состояние запуска (срез E)** — `CreateProjectEnvironment` теперь получает `BootstrapHandle`; данные запуска находятся в `config.runtime`; автоматически созданные плоские свойства срезов и runtime-фасад удалены. `HostProjectContext.from_config` получает команду compose из runtime с запасным значением из Docker layout. Поведение команд для пользователя не изменилось. Документация: ADR-030, `config-zones.md`.
- **Контекст подготовки без алиаса сырого Config (срез C)** — `PrepareContext.config` снят; хелперы и разбор расхождений БД идут через `ports.bootstrap`. Документация: ADR-030, `config-zones.md`.
- **Сборщик compose / ссылки / исходники сервисов на BootstrapHandle (срез D)** — публичные конструкторы и materialize принимают ручку; для drift добавлен `detect_database_drift_for_handle`. Документация: ADR-030, `config-zones.md`.
- **Оценка IDE и превью compose без сырого Config (срез B)** — `prepare/runtime.py` через методы `RuntimePorts`; сброс кэша превью — `BootstrapHandle.clear_runtime_config_preview_cache`; оценка compose — `ComposePreviewPort.run_with_mutable_snapshot` (без `runtime_cache_config`). Coupling: `steps_*.py` и `runtime.py`. Команды `odpm prepare` / `plan` / `up` ведут себя так же. Документация: ADR-030, `config-zones.md`.
- **Шаги подготовки без сырого Config** — секреты, исходники и генерация compose в `prepare/steps_*.py` идут через `BootstrapHandle` (`secrets_session`) и хелперы `PrepareContext`. `tests/test_prepare_config_coupling.py` запрещает в этих файлах `bootstrap.config` / `ctx.config`. Команды `odpm prepare` / `plan` / `up` ведут себя так же. Документация: ADR-030, `config-zones.md`.
- **Config как сборщик (контракт для контрибьюторов)** — карта зон Config; снаружи — `HostProjectContext` / порты, без раздувания плоского фасада. На `BootstrapHandle` — `env_resolver`, `odoo_conf`, `pd_manager`; хелперы `PrepareContext` идут через handle (поведение то же). Документация: ADR-030, `config-zones.md`. Тесты: `test_pipeline_ports`.
- **Явный движок запуска стека (Compose)** — подъём стека вынесен в `dev_project/runtime_backend/` (`ComposeRuntimeBackend`); в `odpm plan` рядом видны `runtime.ensure_base` и `compose.up` (нет при `--skip-start`). `start_containers` — тонкий фасад; список аргументов Compose только у адаптера. Переключателя движка пока нет. Документация: ADR-029, `runtime-backend.md`, `cli.md`. Тесты: `test_runtime_backend`, plan/pipeline.
- **Понятнее зоны подготовки в плане и реестре** — вместо одного `git.materialize`: `git.materialize_developing` → `git.materialize_platform`; клон зависимостей — `git.materialize_dependencies` (до `project.map_folders`, который больше не клонирует). В таблице `odpm plan` — заголовки групп; `image … ensure` по-прежнему: узкая подготовка, затем сборка (задокументировано). Документация: `prepare-zones.md`, ADR-027, `scenarios/ci.md`, `cli.md`. Тесты: контракты реестра/плана/sources_only.
- **Слой lint прогревает хуки pre-commit** — `odpm image lint ensure` запускает `dev_project.bake_pre_commit` в Dockerfile lint (изолированное дерево `.odpm-lint-bake` + commit конфига + `safe.directory` + `install-hooks` в кэш пользователя контейнера), без чужого `.git` в WORKDIR. Повторный bake без изменений индекса пропускает commit. Полный `pre-commit run --all-files` по коду заявки в bake не входит. В отпечаток lint входит `bake_pre_commit.py`; сборке нужна сеть. Документация: ADR-027, `scenarios/ci.md`. Тесты: `test_bake_pre_commit`, `test_image_layers`.
- **Имя базы берётся из команды запуска** — перед стартом Odoo контейнер читает имя базы из `-d` или `--database` своей команды (если флагов несколько, берётся последний) и создаёт эту базу, если её ещё нет. Поле `arguments.d` в смонтированном `.odpm/runtime/config.json` остаётся запасным. Один и тот же образ можно открыть, прогнать тесты или обновить на другой базе без новой сборки. Документация: `cli.md`, `project-layout.md`, `generated-files.md`. Тесты: `test_run_odoo`, `test_run_with_pydevd`.
- **Метка коммита в установленных пакетах** — `scripts/write_build_meta.py` пишет `dev_project/build_meta.json` (в gitignore; попадает в package-data). Установленные deb/rpm/wheel без `.git` печатают `odpm version: … (sha, YYYY-MM-DD)` как checkout. RPM вкладывает файл в tarball после `git archive`. Smoke install deb/rpm требует метку. Документация: `packaging.md`, install deb/rpm. Тесты: `test_version_info`.

### Ломающие изменения

- **Nested deps = только исходники** — при `use_oca_dependencies` nested `odpm.json` больше не наследует `services` / `service_patches` в host compose и не мержит nested top-level `requirements_txt` в venv. Discovery даёт только **git URL** (+ проверки совместимости версий); sidecar’ы и pip объявляйте в **host** `odpm.json` (или плагинах). Удалены `nested_compose.py` и legacy `resolve_dependency_urls`. Миграция: перенести нужные sidecar/`requirements` в потребительский проект. Тесты: `test_dependency_resolver`, `test_nested_odpm_integration`, `test_extension_api_d4`. Документация: `plugins.md`, `user-settings.md`, `platform-fork.md`, ADR-004/009.

### Добавлено

- **Опциональные git worktree по каталогу-тенанту** — `ODPM_GIT_WORKTREE=1` или `--git-worktree`: remote-репозитории материализуются как bare-зеркала в `ODOO_PROJECTS_DIR/mirrors/` и detached worktree в `worktrees/<тенант>/<ключ-репо>/` (`тенант` = имя каталога odpm-проекта). Ссылки в проекте указывают на worktree; `file://` остаётся классическим; при `--no-git-update` reuse только если дерево уже на нужном SHA. Документация: ADR-028, `project-layout.md`, `cli.md`, `env-dotenv.md`, `scenarios/ci.md`. Тесты: `test_git_worktree`.
- **Опциональная очистка устаревших cache-тегов слоёв CI** — `ODPM_IMAGE_PRUNE_STALE=1` или `--image-prune-stale` на `odpm image {platform|deps|app|lint} ensure` / `odpm build`. После успешного ensure (hit или miss, включая вложенные родители) удаляет другие теги `cache-<слой>-…-v-*` с тем же семейством/версией/`build_date` в том же репозитории, оставляя текущий отпечаток; плавающие `mr-*` / publish не трогает. Remote: `crane ls`/`delete` + best-effort `docker rmi` (без crane — мягкий сбой); local — только docker. Проверка наличия без crane по-прежнему fail-fast. Документация: ADR-027, `scenarios/ci.md`, `cli.md`. Тесты: `test_image_layers`, `test_cli_image`.
- **Явные глаголы CLI** — `odpm up` / `prepare` / `init` / `build`; стековые операции `odpm database backup|restore|drop|list` (prepare + compose up); host `database status|ensure-role|pull` без изменений. Глобальный `-V` рядом с `--version`. Слой совместимости 4.8 отображает bare/legacy-флаги с deprecation; в 5.0 голый `odpm` будет печатать справку по подкомандам. CI allowlist различает host и stack `database`. ADR-026. Тесты: `test_cli_normalize`, `test_system_check_policy`. Документация: `cli.md`, `cli-architecture.md`.
- **Compose suffix + port offset** — опциональный `ODPM_COMPOSE_SUFFIX` — полный peer `ODPM_COMPOSE_PREFIX` для physical имён стека (`db-dev`, `acme-odoo-dev`, `-p`); `ODPM_PORT_OFFSET` сдвигает host publish и host-facing порты (`effective_*`), включая debugger при `pydevd_connect`. Фрагменты на диске без offset; `database status` показывает effective postgres port, в снимке — raw. Документация: `env-dotenv.md`, ADR-012/014. Тесты: `test_compose_service_names`, `test_compose_ports`, `test_compose_network`.
- **Remote DB pull** — `odpm database pull` скачивает zip с удалённого Odoo `/web/database/backup` в `BACKUP_DIR` (master password только через env `ODPM_REMOTE_DB_MASTER_PWD`). Builtin `odpm run pull-remote-db` — только shortcut pull+restore; полный пайплайн (restore + `-i`/`-u`/`--set-admin-pass`) собирается в shell из примитива pull. HTTP-хелпер: `dev_project/tools/http_download.py`. Для developer/server. Документация: `cli.md`, `recipes.md`. Тесты: `test_http_download`, `test_database_pull_cli`, `test_recipes`.
- **UX remote pull** — preflight `/web/database/list` (БД найдена / нет); логи auth OK и старта загрузки; heartbeat прогресса через logger; у recipe `capture` stderr остаётся live (pipe только stdout). Тесты: `test_http_download`, `test_database_pull_cli`, `test_recipes`.
- **Линия dev + git stamp в `--version`** — `RELEASE_VERSION` → `4.8.0-dev` (`LATEST_STABLE_RELEASE` остаётся `4.7.0`). `odpm --version` печатает `odpm version: 4.8.0-dev (sha, YYYY-MM-DD)` из git-checkout; на момент введения stamp в установленных пакетах без `.git` печатался только номер (позже — `build_meta.json`, см. Unreleased / Изменено). CI/docs и `mkdocs` `edit_uri` → `4.8.0-dev`. Документация: `release-lines.md`, `packaging.md`. Тесты: `test_version_info`, `test_release_packaging`.

### Исправлено

- **Runtime-конфиг слоя app содержит ``options``** — `prepare_ci_build_context` обновляет секреты, перезагружает манифест и вызывает `generate_odoo_conf_docker_data()` перед записью `runtime/config.json`, чтобы `image app ensure` не отдавал пустой `odoo_config_data` (`KeyError: 'options'` в `wait_for_postgres`). Шаг `template.odoo_conf` в узкий prepare по-прежнему не входит. Документация: ADR-027, `scenarios/ci.md`, `odoo-conf.md`. Тесты: `test_ci_bake_odoo_config`.
- **HTTP ready-probe golden-path** — готовность проверяется через `/web/health` (200), а не `/web/login`: загруженный Odoo с 403/редиректом на login больше не выглядит как «HTTP не поднялся». `wait_for_http_ok` по умолчанию не следует редиректам (принятый 303 осмысленен). При timeout в ошибке snippet тела, заголовки `Server` / `Via` / `Content-Type` и `proxy-env`. Проба не использует `HTTP_PROXY`: `urllib` не считает `127.0.0.1` попадающим в `no_proxy=127.0.0.0/8`, и локальный прокси runner (`:10809`) отвечал 403 раньше, чем запрос доходил до Odoo. Документация: `ci.md`, ADR-006. Тесты: `test_http_wait`, `test_golden_path`.
- **Безопасность `--remote-db` в `database pull`** — имя БД должно быть одним сегментом пути (без `/`, `\` и нулевых байтов); путь архива резолвится строго под `BACKUP_DIR`. Тесты: `test_http_download`, `test_database_pull_cli`.
- **Пустой git URL → ConfigError** — `normalize_repo_url` / `repo_url_for_link` больше не дают `IndexError` на пустых/пробельных URL; host `odoo_git_link` и `dependencies[i]` проверяются при bootstrap. Тесты: `test_deps_lock`, `test_host_config`.
- **Отсутствие compose при probe** — `FileNotFoundError` для `docker` / `docker-compose` при probe capabilities переходит к следующему кандидату (`ensure` → `None`, `resolve` / `check_docker_compose` → `SystemCheckError`) вместо traceback. Тесты: `test_docker_capabilities`.
- **Контракт install-docs + i18n-каталог** — P2-тесты install сверяют текущий `LATEST_STABLE_RELEASE` (4.7.0) и архивную раскладку; ru_RU покрывает msgid remote DB pull. Тесты: `test_install_docs_p2`, `test_ci_i18n`.
- **OCA discovery больше не делает checkout developing** — при `use_oca_dependencies` чтение `oca_dependencies.txt` из developing больше не вызывает `checkout_repository` (раньше дерево уезжало на ветку `odoo_version`). Ветку/коммит оставляет разработчик; checkout по-прежнему через `_should_checkout_developing` (явный `#branch`/`@commit` или pin lock в ci/server). Тесты: `test_dependency_materializer`.
- **Голый `odpm` из `$HOME`** — `~/.odpm` (домашний конфиг) больше не считается project service directory: вместо `TypeError` в `get_developing_project_link` показывается обычное сообщение «это не каталог odpm». Защита: без `--init` / `developing_project` — `ConfigError`. Тесты: `test_phase2_infra`, `test_host_config`.

## [4.7.0] - 2026-09-28

**Стабильный релиз 4.7.0** на ветке `4.7.0`; сменяет **4.6.0** как `LATEST_STABLE_RELEASE`. Scenario overlays, compose prefix/network, layered `.env`, секреты/Infisical, Odoo 20, CI kaniko, recipes и связанный ops-инструментарий. Pre-release **4.7.0-beta** проверил packaging и docs-каналы. Без breaking changes для flat v1 `odpm.json`; возможности 4.7 остаются opt-in.

### Изменено

- **Release gate (R7 / 4.7.0)** — `RELEASE_VERSION` → `4.7.0`; `LATEST_STABLE_RELEASE` → `4.7.0`; deb/rpm packaging синхронизированы; install docs и mike alias `stable` → **4.7.0**.
- **Локальный golden-path** — `scripts/run_golden_path_test.sh` как в CI: сначала `refresh_golden_path_project.sh` (`odpm --skip-start` с git materialize/checkout под `odoo_version`) и preflight, затем HTTP-unittest — уводит платформу с `master` обратно на 19.0 и пересобирает venv при смене `requirements.txt`; пропуск refresh — `ODPM_GOLDEN_PATH_SKIP_REFRESH=1`, пропуск git — `ODPM_GOLDEN_PATH_NO_GIT_UPDATE=1`. Hint для `ModuleNotFoundError` / drift ветки. Документация: `ci.md`.
- **Policy compose (ADR-024)** — дефолты scenario→security и conflict rules (`effective_binds`, password bootstrap) в `policy_compose.PRESETS`; публичная фабрика по-прежнему `ScenarioPolicy.from_scenario`; в `security_profiles` — parsers/binds и lazy forwarders. Тесты: `test_policy_compose`. Документация: ADR-024, `security.md`, References ADR-023.

### Добавлено

- **Локальные sidecar gates (`user_settings.sidecars`)** — карта логическое имя compose-sidecar → boolean; `false` убирает сервис из plan fragments, `.odpm/compose/fragments/` и `docker-compose.yml` (после `service_patches`); отсутствие/`true` — оставить. Strict JSON boolean; `db`/`odoo` запрещены. ADR-025. Тесты: `test_sidecar_gates`, compose document/fragments. Документация: `user-settings.md`, `config-split.md`, `plugins.md`.
- **Host-рецепты (`odpm run`)** — phased host-рецепты с re-exec odpm; линейные YAML в `.odpm/recipes/`; builtin `apply-modules-from-diff` для server (diff → условные `-i`/`-u` → `record-applied`). `run` в CI allowlist; end-to-end apply через `run` в сценарии `ci` не поддерживается. Тесты: `test_recipes`. Документация: `recipes.md`, `deploy-marker.md`, `cli.md`, `server.md`.
- **Модули из git diff + маркер деплоя** — `odpm modules diff` / `record-applied`; baseline `--diff-base` > `ODPM_DIFF_BASE` > `CI_MERGE_REQUEST_DIFF_BASE_SHA` > `.odpm/deploy/last_applied.json`; форматы text/shell/json; `modules` в CI allowlist. Тесты: `test_module_diff`. Документация: `deploy-marker.md`, `cli.md`, `server.md`, `generated-files.md`.
- **Списки модулей в CLI для `-i` / `-u`** — необязательный CSV модулей после `-i`/`-u` перекрывает `init_modules` / `update_modules` на этот запуск; голые флаги по-прежнему читают `user_settings.json`. `--export-po-files` берёт settings, если не передан `-u CSV`. Пустой CLI-список — `ConfigError`. Тесты: `test_host_cli_args`, `test_cli_module_lists`. Документация: `cli.md`, `user-settings.md`, `local-dev-from-scratch.md`.
- **Профили безопасности (ADR-023)** — `convenience` / `hardened` в `ScenarioPolicy` (`ODPM_SECURITY_PROFILE` / `--security-profile`; дефолты от сценария). Hardened bootstrap ключей `odpm.db_manager_password` + `odpm.db_default_admin_password` в `.odpm/secrets.json` при новых settings со ссылками; deep-expand `${@secret:}` / `${VAR}` по всему `user_settings.json` (двухфазный bootstrap для Infisical); WARNING на plaintext парольные поля в raw (без rewrite). Publish binds для developer/server от профиля; `ci` сохраняет scenario-owned binds и не делает password bootstrap. Тесты: `test_security_profiles`, `test_scenario_policy`. Документация: `security.md`, ADR-023, `cli.md`, scenario pages.
- **Поддержка Odoo 20.0** — `ODOO_LATEST_VERSION` = `20.0`; карта дефолтов: Debian 13, Python 3.14, PostgreSQL 18; pins debugger/venv bootstrap для Python 3.14. При создании default-manifest пропущенные `python_version` / `distro_*` / `postgres_version` берутся из карты версии (в т.ч. частичный developing `odpm.json`). Тесты: `test_host_config`. Golden-path CI и публичные demo-примеры остаются на Odoo 19.0.
- **Override gevent для Python 3.14** — в `requirements.txt` Odoo для `python_version >= 3.13` всё ещё выбирается `gevent==24.11.1` (отдельного pin для 3.14 нет); sdist не собирается на 3.14. odpm переписывает pin на `gevent==26.9.0` (cp314 wheels) и для спец-установки gevent, и для `-r`. Тесты: `test_bake_venv`.
- **Override libsass для Python 3.14** — Odoo пинит `libsass==0.22.0`; sdist `setup.py` падает на 3.14 (`ast.Constant` без `.s`), manylinux aarch64 wheel нет (на Apple Silicon / arm64 это видно раньше, чем на x86). odpm переписывает на `libsass==0.23.0` при Python ≥3.14; в Debian base image остаётся `build-essential` для сборки sdist на arm64. Тесты: `test_bake_venv`.
- **Layout тома PostgreSQL 18+** — у официальных образов `postgres:18+` mount `/var/lib/postgresql` (PGDATA `…/{major}/docker`); odpm compose, host bind, `postgres --single -D` и fingerprints кластера следуют этому layout, для ≤17 остаётся `/var/lib/postgresql/data`. Тесты: `test_postgres_paths`.
- **Override профиля base image (4.7.0-beta)** — необязательный `ODPM_BASE_IMAGE_PROFILE` (`full` / `medium` / `ci`) в process env или layered `.env` перекрывает дефолтный профиль Dockerfile сценария, не меняя остальную `ScenarioPolicy`; невалидное значение → fallback с warning. Поправка ADR-007. Тесты: `test_dockerfile_profiles`. Документация: `env-dotenv.md`, `adr-007-base-image-profiles.md`, `developer.md`, `ci.md`, `server.md`, `generated-files.md`.
- **Scenario-aware odoo_conf frozen keys (ADR-022)** — global frozen (`addons_path`, `data_dir`, `admin_passwd`, `http_port`) во всех сценариях; `db_*` разрешены только в effective `ci` (внешняя БД через обычный `scenarios.ci.odoo_conf.options`, опционально `${@secret:}`); derived `ci_manifest_db_override` пропускает ложный regen `template.odoo_conf` и drift `db_host_mismatch`. Тесты: `test_manifest_odoo_conf`, `test_manifest_scenario_overrides`, `test_odoo_conf_ci_db_override`. Документация: ADR-022, `odoo-conf.md`, `odpm-json.md`, `ci.md`.
- **Провайдеры секретов + Infisical (ADR-021)** — протокол `SecretsProvider` (`file` + Infisical Universal Auth через stdlib REST, без новых pip-зависимостей); один fetch на процесс (`ensure_secrets_source` + session); prepare-шаг `secrets.fetch` перед `secrets.materialize`; `secrets.provider` в manifest v2 (overlay заменяет объект); CLI `--secrets-provider` и env `ODPM_SECRETS_PROVIDER` / `INFISICAL_*`; CI bake всегда вызывает `ensure` на той же session. `--plan` + `${@secret:}` может сходить в API на setup. Тесты: `test_secrets_providers_resolve`, `test_secrets_provider_file`, `test_secrets_provider_infisical`, `test_infisical_client`, `test_secrets_fetch_prepare`. Документация: ADR-021, `secrets.md`, `odpm-json.md`, `env-dotenv.md`, `cli.md`.
- **CI prepare-only policy (4.7+)** — `SystemCheckPolicy` пропускает Docker daemon / compose CLI probe для `ci` + `kaniko` + `direct` + `--skip-start`/`--build-image`; structural compose validate остаётся; bare `odpm` в `ci` без allowlist — ошибка; layered dotenv прокинут в resolve builder; ADR-017. Тесты: `test_system_check_policy`, `test_odpm_pipeline`, `test_ci_image_build_backends`. Документация: `ci.md`, `env-dotenv.md`, `tools-by-scenario.md`.
- **Scenario-driven env wizard (4.7+)** — интерактивный `.env` сначала спрашивает `ODPM_SCENARIO`; ветка `ci` — builder/Kaniko mode (default `direct`)/registry/push без портов; ADR-018. Тесты: `test_user_env_ci_wizard`, `test_user_env_debugger`. Документация: `env-dotenv.md`.
- **Kaniko base image build (4.7+)** — base через `ImageBuildBackend`; при `kaniko` base всегда push в `ODPM_BASE_IMAGE_REGISTRY` (fail-fast без registry); push final независим; ADR-019. Тесты: `test_project_env_modules`, `test_ci_image_build_backends`. Документация: `ci.md`, cross-link ADR-016.
- **Compose `privileged` / `pid` на sidecar (4.7+)** — whitelist `privileged` (boolean) и `pid` (строка, напр. `host` / `service:<name>`) в manifest `services` / `service_patches` (schema + passthrough + `${VAR}` / `${@service:}` / `${@secret:}` в `pid`); structural checks. Тесты: `test_manifest_v2_reader`, `test_env_substitution`, `test_compose_validate`, `test_compose_fragments`. Документация: `odpm-json.md`, `plugins.md`, ADR-009.
- **Compose `hostname` / `healthcheck` на sidecar (4.7+)** — whitelist `hostname` и Compose-shaped `healthcheck` в manifest `services` / `service_patches` (schema + passthrough + `${VAR}` / `${@service:}` / `${@secret:}` в строках); structural checks. Тесты: `test_manifest_v2_reader`, `test_env_substitution`, `test_compose_validate`, `test_compose_fragments`. Документация: `odpm-json.md`, ADR-009.
- **Бэкенды сборки CI-образа (4.7+)** — сменные `docker` (по умолчанию) и `kaniko` для `odpm --build-image`; CLI `--image-builder` / `--image-push` и env `ODPM_CI_IMAGE_BUILDER` / `ODPM_CI_IMAGE_PUSH` / настройки Kaniko executor; ADR-016. Тесты: `test_ci_image_build_backends`. Документация: `ci.md`, `cli.md`, `env-dotenv.md`.
- **Manifest `odoo_conf`: доп. секции INI (4.7+)** — рядом с `options` можно объявлять секции модулей (`redis_server`, `s3_server`, …); schema + deep merge + `${@secret:}` / `${@service:}`. Reserved keys только в `options`. Тесты: `test_manifest_odoo_conf`, `test_odoo_conf_builder`. Документация: `odpm-json.md`, `odoo-conf.md`.
- **`${@secret:<ключ>}` в manifest (4.7+)** — подстановка значений из `.odpm/secrets.json` в `services` / `service_patches` / hooks / `odoo_conf` (ключи с точкой); нужен файл секретов или `--secrets-file` (импорт до Config bootstrap); заглушки отклоняются; осознанный дубль в generated compose YAML для sidecar. Тесты: `test_env_substitution`, `test_secret_refs`, `test_odpm_pipeline`. Документация: `odpm-json.md`, `secrets.md`, `plugins.md`.
- **`${@service:<имя>}` в compose-полях (4.7+)** — logical имена сервисов (`db`, `odoo`, sidecars) раскрываются в physical с учётом `ODPM_COMPOSE_PREFIX` / `POSTGRES_SERVICE_NAME` в whitelist `services` / `service_patches` (`environment`, `command`, …) и argv hooks; поправка ADR-012. Документация: `docs/reference/odpm-json.md`, `docs/reference/env-dotenv.md`. Тесты: `test_env_substitution`, `test_compose_service_prefix`, `test_compose_service_names`.
- **Manifest `service_sources` (4.7+)** — именованные git-ссылки для sidecar/build-контекстов в manifest v2; prepare `sources.materialize` клонирует в `${ODOO_PROJECTS_DIR}/service-sources/<name>`; подстановка `${@source:<name>}` и env `ODPM_SOURCE_*`; валидация `services.*.source`; map `service_sources` в `deps.lock.json`; не попадает в `addons_path`. ADR-015. Документация: `docs/reference/service-sources.md`. Тесты: `test_service_sources_manifest`, `test_service_sources_materialize`, `test_service_sources_lock`, `test_service_sources_addons_path`, расширенный `test_env_substitution`.
- **Manifest `secrets.required` (4.7)** — блок `secrets` в manifest v2 (и scenario overlays): обязательные ключи в `.odpm/secrets.json`; предупреждения на `odpm manifest validate` и `odpm plan`; остановка до compose при `required: true` и отсутствующих/заглушечных секретах. Тесты: `test_manifest_secrets_policy`.
- **Scenario overlay `hooks` и `dependencies` (4.7)** — lifecycle hooks и дополнительные git-зависимости в `scenarios.*`; merge с корнем (hooks — append по фазам; dependencies — append + dedupe как у `requirements`); effective slice в `ManifestView.hooks`, flat `dependencies` и шаги `odpm plan`. Поправка ADR-011. Тесты: `test_manifest_scenario_overrides`, `test_manifest_v2_reader`, `test_manifest_hooks`, `test_scenario_plan_matrix` (A18b).

### Изменено

- **Роли PostgreSQL: app NOSUPERUSER + admin `postgres`** — compose `POSTGRES_USER=postgres`; `ensure_app_role` всегда reconcile `postgres` (SUPERUSER) и `odoo` (`LOGIN NOSUPERUSER CREATEDB`), ставит `unaccent`/`pg_trgm` на `template1`, single-user bootstrap обеих ролей при отсутствии login-admin. Общий пароль `POSTGRES_ODOO_PASS`. Тесты: `test_database_ensure_role`, `test_postgres_admin`. Документация: `database-state.md`, `security.md`.
- **Сценарий server: все published ports на `127.0.0.1`** — Odoo, Gevent и sidecars (не только Postgres). `ScenarioPolicy.bind_published_ports_localhost`. Тесты: `test_compose_generator`, `test_scenario_policy`. Документация: `server.md`, `security.md`.
- **Ubuntu base image Odoo убран** — удалены экспериментальные `ubuntu_*_dockerfile` и `DISTRO_INFO["ubuntu"]`; `distro_name=ubuntu` (или неизвестный distro/version) → `ConfigError`. Host `.deb` на Ubuntu и GHA `ubuntu-*` не затронуты. Документация: `odpm-json.md`, ADR-007.

- **Golden-path refresh принимает baseline DB drift в CI** — `refresh_golden_path_project.sh` / remedi ate передают `--accept-database-drift` для `postgres_major`, `odpm_scenario` и `data_dir_empty_changed` (без TTY); не для `data_path` / `app_role_missing`. Если Postgres не поднимается после major-bump — wipe volume + remedi ate; fail-fast при `odoo_version` не `19.x`. Тесты: `test_golden_path`. Документация: `docs/contributing/ci.md`.
- **Сценарий server клонирует platform через git** — как `developer`: prepare `git.materialize`; убрана legacy-загрузка nightly zip (`PlatformSourcesService`), хелперы free-space/Yandex Disk и `get_platform_sources`. Фиксация версии — `odoo_build_date` / `--odoo-build-date`. Документация: `docs/scenarios/server.md`, `docs/operations/non-interactive.md`.
- **Golden-path CI ≤9 мин** — job `timeout-minutes: 9` в `release-packages.yml` / `ci-docker.yml`; refresh с `ODPM_GOLDEN_PATH_AUTO_REMEDIATE=1` (remedi ate при несовместимой схеме: `base` 19.x + `web`, и `res_lang.short_time_format` только если смонтированный Odoo ещё объявляет поле); HTTP wait `ODPM_GOLDEN_PATH_TIMEOUT=60`. Установка `.deb`: `sudo -n` fail-fast + `timeout 60` (без `-E`: узкий sudoers без SETENV); шаблон узкого NOPASSWD `scripts/ci/github-actions-runner-sudoers.example`. Документация: `docs/contributing/ci.md`, ADR-006.
- **Новые проекты:** в `user_settings.json` по умолчанию `create_demo: false`.
- **Сценарий server:** в compose для `db` и `odoo` задаётся `restart: unless-stopped` (переживает перезагрузку хоста).

### Исправлено

- **Checker ждёт БД из `-d` после recovery Postgres** — после credentials к системной `postgres` дополнительно wait целевой БД CLI `-d` (retry при recovery / not-yet-accepting); отсутствующая БД не валит wait (`ensure_database_exists` создаст). Timeout 60s на шаг verify. Тесты: `test_postgres_waiter`, `test_database_checker_wait`. Документация: `database-state.md`.
- **API БД checker для Odoo 20** — `OdooDbOps` на major ≥ 20 использует `odoo.modules.db` (`exist` / `create` / `drop` / `list_dbs` / `dump` / `restore`); для более старых версий остаётся `odoo.service.db`. Пустой/`false` `db_country_code` → `None` для `create`. Bootstrap вызывает `parse_config(..., setup_logging=True)` на 20+, чтобы убрать DeprecationWarning. Тесты: `test_odoo_db_ops`. Документация: `database-state.md`.
- **Golden-path: устаревшее имя postgres-сервиса** — после `odpm`, который перегенерирует compose (например legacy `POSTGRES_SERVICE_NAME=db-dev` → дефолт `db`), refresh/remedi ate заново читают physical имя сервиса из `docker-compose.yml` перед следующим `docker compose up`/`exec`, чтобы не было `no such service: db-dev`. Тесты: `test_golden_path`. Документация: `docs/contributing/ci.md`.
- **Gate `${@secret:}` учитывает сценарий** — bootstrap не сканирует чужие `scenarios.*`; только effective slice активного `ODPM_SCENARIO` (как `secrets.required` / `load_manifest`). CI/server без refs в своём slice не требуют `.odpm/secrets.json`, если refs только в `developer`. Тесты: `test_secret_refs`. Документация: `secrets.md`.
- **Kaniko `direct`: запуск executor с привилегиями** — `ODPM_KANIKO_EXECUTOR_WRAPPER`, `ODPM_KANIKO_EXECUTOR_EXTRA_FLAGS`, opt-in `ODPM_KANIKO_EXECUTOR_SUDO=1`; preflight при non-root без wrapper/sudo. ADR-016 дополнен. Тесты: `test_ci_image_build_backends`.

## [4.7.0-beta] - 2026-06-23

**Pre-release 4.7.0-beta** на ветке `4.7.0-dev`; stable-линия остаётся **4.6.0** (`LATEST_STABLE_RELEASE`). Scenario overlays в manifest, префикс compose-стека, layered `.env` на хосте, compose-сеть стека. Без breaking changes для flat v1 `odpm.json`; возможности 4.7 по-прежнему opt-in.

### Добавлено

- **Per-scenario overlays в manifest (4.7)** — необязательный блок `scenarios.developer` / `server` / `ci` в manifest v2 для `odoo_conf`, `services`, `service_patches` и `requirements` по сценарию; effective slice при load и `odpm manifest validate`; runtime wire в `odoo.conf`, requirements, compose fragments и plan preview. ADR-011. Тесты: `test_manifest_scenario_overrides`, расширения `test_manifest_v2_reader`, `test_compose_fragments`, `test_scenario_plan_matrix`.
- **Префикс compose-стека из `.env` (4.7)** — необязательный `ODPM_COMPOSE_PREFIX` для полной изоляции стека: физические ключи сервисов (`{prefix}db`, `{prefix}odoo`), том postgres, имя проекта Docker Compose (`-p` / `name:` в YAML), автоматическое переписывание `depends_on` и manifest sidecars; без префикса — прежний `POSTGRES_SERVICE_NAME`. Runtime CLI и снимок database drift включают physical names и `compose_project_name`. ADR-012. Тесты: `test_compose_service_names`, `test_compose_service_prefix`, `test_compose_runtime`, `test_compose_exec`, `test_database_drift`.
- **Compose-сеть стека из `.env` (4.7)** — необязательные `ODPM_COMPOSE_NETWORK` / `ODPM_COMPOSE_NETWORK_EXTERNAL` для одной именованной сети (managed bridge или external proxy) на весь стек; без переменных — implicit default; prefix для managed; warning в `manifest validate` при `networks: ["stack"]` без matching `.env`. ADR-014. Тесты: `test_compose_network`, `test_compose_validate`, расширения `test_manifest_scenario_overrides`, `test_user_env_bootstrap`, `test_env_substitution`.

### Изменено

- **Layered `.env` на хосте (4.7)** — при чтении merge `~/.odpm/.env` (база) и project `.env` (overlay; project побеждает по ключу); write target без изменений. Ранний `ODPM_LOCALE` и `${VAR}` в manifest используют effective dict. ADR-013. Тесты: `test_user_env_bootstrap`, `test_odpm_locale_env`, `test_env_substitution`.
- **Снимок compose fragments** — `.odpm/compose/fragments/services.snapshot.json` включает `odpm_scenario`; смена `ODPM_SCENARIO` помечает fragments как stale.
- **Release gate (R7 / 4.7.0-dev)** — `RELEASE_VERSION` → `4.7.0-beta`; `LATEST_STABLE_RELEASE` остаётся `4.6.0`; CI/docs workflows на `4.7.0-dev`; deb/rpm pre-release packaging синхронизирован; install docs и documentation-versions hub указывают **4.7.0-beta** в APT/YUM **testing**.

## [4.6.0] - 2026-06-23

**Stable-релиз 4.6.0** на ветке `4.6.0-dev`; заменяет **4.5.0** как `LATEST_STABLE_RELEASE`. Debt closure D1–D5 (compose `service_patches`, config hub phase 2, plugin API 1.1, структурная валидация compose, ops hygiene) плюс compose UX в manifest и переопределения `odoo_conf`. Pre-release **4.6.0-beta** проверил packaging, каналы документации и integration-гейты. Без breaking changes для flat v1 `odpm.json`; возможности manifest v2 по-прежнему opt-in.

### Добавлено

- **Manifest v2 compose UX (4.6)** — раскрытие `${VAR}` в `services` / `service_patches` при чтении manifest; `${VAR}` в argv `hooks` при выполнении с merged subprocess env; поля `user` / `tty` у sidecar в `composeService`; документация (`plugins.md`, `odpm-json.md`), обновление ADR-009. Тесты: `test_env_substitution`, `test_manifest_hooks`, `test_manifest_v2_reader`, `test_compose_fragments`, `test_compose_validate`.
- **Переопределения `odoo_conf` в manifest (4.6)** — необязательный `odoo_conf.options` в manifest v1/v2 для командных настроек Odoo в git; политика reserved keys блокирует ключи, которыми управляет odpm (`addons_path`, `data_dir`, `db_*`, `admin_passwd`, `http_port`); приоритет merge: дисковый `odoo.conf` → manifest → odpm-managed; `${VAR}` в значениях `odoo_conf`; `odpm manifest validate` проверяет политику. Документация (`odpm-json.md`, `odoo-conf.md`), каталог i18n. Тесты: `test_manifest_odoo_conf`, `test_odoo_conf_builder`, `test_manifest_contract`.
- **Unit gate plan/dry-run** — `tests/test_scenario_plan_matrix.py`: задокументированное поведение `odpm plan` и manifest CLI без Docker daemon (сценарии `developer` / `server` / `ci`); таблица трассировки `tests/PLAN_MATRIX.md`; раздел в `docs/contributing/ci.md`.

### Исправлено

- **Ложные срабатывания `--plan-strict` на шагах compose** — флаги `plan_strict` и `plan_format` исключены из сравнения preview runtime config (`PLAN_ONLY_ARGUMENT_KEYS`): при уже материализованном runtime config `compose.service` / `compose.generate` больше не помечаются как обязательные изменения только из‑за `--plan-strict`.

### Изменено

- **Release gate (R6 / 4.6.0)** — `RELEASE_VERSION` → `4.6.0`; `LATEST_STABLE_RELEASE` → `4.6.0`; deb/rpm packaging синхронизирован; install docs и alias mike `stable` указывают на **4.6.0**.

## [4.3-rc1] - 2026-06-08

**Релизная линия 4.3-rc1; формат manifest `odpm.json` (`odpm_version`) и `odpm --version` остаются на линии 4.0.**

### Добавлено

- **VS Code `extraPaths` из графа Odoo-репозиториев** — `PythonAnalysisPathsBuilder` заполняет `python.analysis.extraPaths` в генерируемом `.vscode/settings.json` из platform, developing, зависимостей, subproject roots и venv; предпочитает относительные пути симлинков. Тесты: `test_vscode_python_paths.py`. Документация: `vscode-debug.md`, `generated-files.md`.
- **Автоустановка `odoo-stubs` в сценарии developer** — `normalize_odoo_stubs_requirements()` добавляет git-пин [odoo-ide/odoo-stubs](https://github.com/odoo-ide/odoo-stubs) по мажорной версии Odoo (≤ 18); для Odoo ≥ 19 не добавляется (встроенный typing). На server/ci удаляется, как debugger-пакеты. Тесты: `test_ide_stubs_requirements.py`, `test_scenario_policy.py`. Документация: `vscode-debug.md`.
- **Подстановка `${VAR}` в manifest (MVP)** — `${VAR}` / `${VAR:-default}` и экранирование `$$` в whitelist-полях: host `odpm.json` (`dependencies`, `odoo_git_link`), host `user_settings.developing_project`, вложенный `odpm.json` в зависимостях. `EnvResolver`: `os.environ` перекрывает project `.env`; раскрытие сразу после `json.load`. Отсутствующая переменная → локализованный `ConfigError`. В `deps.lock.json` — уже раскрытые URL/пути (тесты `test_env_substitution_lock_integration.py`). Документация RU: `odpm-json.md`, `user-settings.md`, `git-links.md`, `env-dotenv.md`, `config-hierarchy.md`, `deps-lock.md`, `non-interactive.md`, `team-coordinator.md`. i18n для ошибки missing var.
- **План architecture debt восстановлен как status doc** — `docs/contributing/architecture-debt.md` (ретроспектива G/C/E); синхронизирован `todo.md`. Локальное правило Cursor обновлено (`.cursor/` в gitignore).
- **CI secrets import smoke (TD-FEAT-09 MVP)** — `tests/test_ci_secrets_smoke.py`: `--secrets-file` → materialize → mount в compose (developer); в `ci` шаг `secrets.materialize` — `skip`. Шаг в `ci-docker.yml`. Документация: `docs/operations/secrets.md` (пример GitHub Actions).
- **Метаданные PyPI и ручной workflow публикации** — расширен `pyproject.toml` (зависимость `packaging`, GPL-3.0-or-later, URLs, classifiers); [`.github/workflows/publish-pypi.yml`](.github/workflows/publish-pypi.yml) только через `workflow_dispatch` (по умолчанию TestPyPI). Тесты: `test_pyproject_packaging.py`. Документация: `docs/contributing/packaging.md`.
- **Расширяемые debugger backends (этап 2) — `pydevd_connect` / PyCharm Debug Server** — backend `PydevdConnectBackend`: контейнер подключается к IDE через `pydevd-pycharm` (`run_with_pydevd`, in-process `runpy` после `settrace`). Compose `DEV_EXTRA_HOSTS` для `pydevd_connect`; без publish debugger-порта. `PycharmConfigurator` → `.run/Odoo Debug Server.run.xml`; wizard `connect_host` / `suspend`; preview шага `pycharm.settings` по backend. Тесты: `test_run_with_pydevd.py`, расширения compose/profile/pycharm/user_env. Документация: `vscode-debug.md`, `env-dotenv.md`, `generated-files.md`. **Примечание:** end-to-end smoke с PyCharm Pro в CI не фиксировался.
- **Расширяемые debugger backends (этап 1)** — пакет `dev_project/debugger/`: реестр с `debugpy_listen`, `resolve_debugger_backend()`, `normalize_debugger_requirements()`. В `.env`: `ODPM_DEBUGGER_BACKEND`, `ODPM_IDE`, `ODPM_DEBUGGER_CONNECT_HOST`, `ODPM_DEBUGGER_SUSPEND` (интерактивный wizard для backend/IDE в `developer`). Опциональный объект `ContainerConfig.debugger`; `run_odoo.build_odoo_exec_argv` через реестр backends. `debug-profile.json` schema v2 (`backend`, `direction`) с апгрейдом v1. `PycharmConfigurator` → `.run/Odoo Remote Attach.run.xml` (Attach to DAP); `RuntimeCoordinator.configure_ide()`; шаг плана `pycharm.settings`. Тесты и документация: `vscode-debug.md`, `generated-files.md`, `env-dotenv.md`.
- **IDE-neutral `DebuggerProfile` v1 (`profile_only`)** — `dev_project/project_env/debug_profile.py`: схема профиля отладчика, builder path mappings, запись `.odpm/runtime/debug-profile.json` при `include_debugpy` (до настройки VS Code). `VscodeConfigurator` берёт mappings и attach-параметры из профиля; symlink aliases с нормализацией `realpath`. В `odpm plan` — шаг `ide.debug_profile`, preview/diff в `plan/debug_profile_preview.py`. Тесты и документация (`vscode-debug.md`, `generated-files.md`).

### Изменено

- **`BootstrapState` (A4-2 C-7)** — bootstrap-поля (`developing_project` link, platform link, пути manifest, raw JSON, флаги загрузки) вынесены в `BootstrapState` (`config.bootstrap`); на `Config` сохранены property-shim для обратной совместимости. `developing_project` убран из user slice facade (строка остаётся в `UserSettingsState`). `bootstrap_phases` используют `config.bootstrap` внутри. Тесты: `ConfigBootstrapStateTests` в `test_host_config`.
- **`--init --branch` синхронизирует developing до чтения `odpm.json`** — если в клоне уже есть `odpm.json` (например на default branch), при указании `--branch` выполняются checkout и симлинки на проект, а не пропуск git. Исправляет ошибку версии и отсутствие symlink при повторном init. Тесты: `test_developing_repo_materializer.py`.
- **`ScenarioPolicy.skip_ide_config`** — переименовано с `skip_vscode`; отключает генерацию конфигов VS Code и PyCharm (в `ci` IDE-файлы не создаются). Свойство `skip_vscode` оставлено как read-only alias.
- **`release-packages`: артефакты на push в ветки** — workflow на push в `4.0-beta` / `4.0-rc1` / `main` (не только тег `v*` / `workflow_dispatch`); combined-артефакт Actions `release-packages` (`.deb`, `.rpm`, `SHA256SUMS`). GitHub Release — только по тегу. README EN+RU, матрица CI.
- **`VscodeConfigurator`: symlink `pathMappings`** — в `launch.json` добавляются alias-пути для симлинков в корне проекта и в `dependencies/` (тот же `remoteRoot`, что у смонтированного real path). Исправляет серые breakpoints при открытии модулей через `project/...` в дереве odpm-проекта вместо `~/odoo_projects/...`. `tests/test_vscode_debugger_mappings.py`.
- **Wizard `.env`: без вопроса про SSH-ключ** — при первом запуске wizard больше не спрашивает `PATH_TO_SSH_KEY`; в создаваемом `.env` ключ пустой, git использует обычный OpenSSH/ssh-agent. Параметр остаётся опциональным advanced override в `.env` / env. README EN+RU обновлены.
- **`ODPM_LOCALE` в `.env` (A1c / L-track)** — опциональная локаль host CLI в project `.env` или `~/.odpm/.env`; пустой ключ — система/`LANG`. `resolve_effective_locale()` + ранний bootstrap из project `.env` до cli guards; интерактивный wizard спрашивает локаль; `tests/test_odpm_locale_env.py`. README EN+RU: таблица приоритетов. Не путать с `db_lang` (язык БД Odoo).
- **Lazy import `CiImageBuildService` на host** — `project_env.services` подгружает `CiImageBuildService` (и `bake_venv`) только для `--build-image`; обычный `odpm` / `--init` больше не импортирует `bake_venv` при старте. Subprocess import test в `test_protocols_and_imports`.
- **Дефолт `check_system: true`** — новые проекты после `odpm init` и manifest без явного ключа получают beginner-проверки git/docker и `ensure_base_image` при первом запуске (исправляет пропуск сборки base image при отсутствии ключа). CI minimal fixture по-прежнему с явным `"check_system": false`. README EN+RU описывают дефолт.
- **RPM package (B2)** — `packaging/odpm.spec` (pyproject `%pyproject_*` на Fedora 41+), `packaging/rpmlint.toml`, `scripts/build_rpm.sh`, `scripts/smoke_rpm_install.sh`; [`.github/workflows/release-packages.yml`](.github/workflows/release-packages.yml) добавляет job **rpm** + **publish** (`.deb` + `.rpm` + `SHA256SUMS`). README EN+RU: установка на Fedora.
- **Debian package (B1)** — каркас `debian/` (`control`, `rules`, `changelog`, `copyright`); `scripts/build_deb.sh`, `scripts/smoke_deb_install.sh`; [`.github/workflows/release-packages.yml`](.github/workflows/release-packages.yml) собирает `odpm_*_all.deb` по тегу + `workflow_dispatch`, lintian + install smoke на Ubuntu 24.04, артефакты GitHub Release + `SHA256SUMS`. README EN+RU: **рекомендуемая установка** = `.deb` из Releases. `bake_venv` / `check_virtualenv` используют `packaging` (не `pip._vendor`); deb **Depends** на `python3-packaging`.
- **Lint CI (A2)** — gate **ruff** на `dev_project/`, `tests/`, `odpm.py`: `[tool.ruff]` в `pyproject.toml`, `scripts/lint.sh`, `.pre-commit-config.yaml` (опционально), blocking job **`lint`** в `.github/workflows/ci.yml`. Baseline: неиспользуемые импорты, `TYPE_CHECKING` для `HostProjectContext`, `raise ... from err`, `FrozenInstanceError` в тестах. README EN+RU описывают локальный lint и pre-commit.
- **`dev_project/host_summaries.py` (A1b)** — локализованные human summaries на host для prepare/compose (`log_prepare_*`, `log_starting_containers`, подсказка при ошибке compose); raw-логи контейнера без изменений (English). Каталог + `tests/test_human_summaries.py`; таблица трёх уровней i18n в README EN+RU.
- **`dev_project/translations.py` (A1)** — host CLI переведён на GNU gettext (`_()`, `set_locale()` читает `LC_ALL` / `LANG`); inline-словарь `translations` удалён. Русский каталог `dev_project/i18n/ru_RU/LC_MESSAGES/main.{po,mo}`; `package-data` включает `.mo`. `scripts/sync_i18n_catalog.py` пересобирает каталоги; `scripts/check_i18n_catalog.py` сверяет msgid в коде с таблицей ru_RU; README EN+RU описывают `xgettext` / `msgmerge` / `msgfmt`. `tests/test_translations.py` проверяет локаль `ru_RU`. По итогам аудита: `*.mo` в git, сброс локали в тестах, удалены one-shot migration scripts, очищен stub `en_US`, убраны мёртвые импорты `translations`.
- **`dev_project/git/runner.py`** — `GitRunner` вынесен из `GitOperations`: сборка git-argv (в т.ч. SSH) и вызов `run_checked`; `GitOperations` делегирует через `_build_git_cmd` / `_run_git`. Unit-тесты проверяют argv, cwd по умолчанию и явный cwd.
- **`dev_project/git/clone.py`** — `RepoCloneService` вынесен из `GitOperations`: жизненный цикл клонирования (`check_project`, `force_clone_repo`, `clone_repo`, `check_repo_url`); `GitOperations` делегирует через тонкие обёртки. Изолированные unit-тесты проверяют нормализацию URL, cwd при clone, shallow clone для platform и отсутствие `chdir` в `check_project`.
- **`dev_project/git/checkout.py`** — `CheckoutService` вынесен из `GitOperations`: оркестрация checkout (`checkout*`, `switch_to_branch`, low-level `_git_*`); `GitOperations` делегирует через тонкие обёртки. `apply_build_date` использует `CheckoutService.ensure_branch_exists`. Изолированные unit-тесты проверяют пропуск pull при явном commit, hard `switch_to_branch`, флаги `checkout_repository` и fetch для explicit commit.
- **`dev_project/git/build_date.py`** — `BuildDateResolver` вынесен из `GitOperations`: разрешение odoo build-date (`resolve_head_sha`, `resolve_commit_by_build_date`, `fetch_history_for_build_date`, `resolve_commit_with_fetch`, `apply_build_date`); `GitOperations` делегирует через тонкие обёртки. `apply_build_date` использует `CheckoutService.ensure_branch_exists`; `resolve_commit_with_fetch` сохраняет callback `link._fetch_history_for_build_date`. Добавлены `BuildDateResolverTests`; сценарии `test_git_build_date` без изменений.
- **`dev_project/git/link.py`** — `HandleOdooProjectLink` собирает `GitRunner`, `RepoCloneService`, `CheckoutService` и `BuildDateResolver` через `_wire_git_services()`; **`dev_project/git/operations.py` удалён**. Публичный API link без изменений; partial-link helpers в тестах вызывают `_wire_git_services()`. `HandleOdooProjectLinkGitServicesTests` заменяют `GitOperationsTests`.
- **`dev_project/config/manifests/`** — `UserSettingsReader` и `OdpmJsonReader` вынесены из бывшего фасада `ConfigLoader`; `odpm_json_writer.rewrite_odpm_json` записывает default manifest. `OdpmJsonReaderTests`, `UserSettingsReaderTests` и `OdpmJsonWriterTests` в `test_host_config`.
- **`dev_project/config/defaults/factory.py`** — `ConfigDefaultsFactory`: `get_developing_project_link`, `create_default_user_setting_json_content`, `create_default_odpm_json_content` (включая interactive prompt выбора версии Odoo); подключается через `ConfigBootstrapContext.defaults` и callbacks manifest readers. `ConfigDefaultsFactoryTests` в `test_host_config`; `test_noninteractive_init` патчит `defaults.factory`.
- **`dev_project/config/artifacts/deprecated.py`** — `DeprecatedConfigHandler`: миграция legacy `config.json` и сканирование deprecated placeholders в шаблонах; подключается через `ConfigBootstrapContext.deprecated` в bootstrap и layout. `DeprecatedConfigHandlerTests` в `test_host_config`; `test_template_upgrade` без изменений.
- **`dev_project/config/transforms/`** — `beautify_module_list` и `OdooBuildDateResolver` вынесены: нормализация списка модулей и разрешение build date; bootstrap подключает transforms через `ConfigBootstrapContext.build_date` и прямой импорт `beautify_module_list`. `ConfigTransformsTests` в `test_host_config`.
- **`dev_project/config/bootstrap_context.py`** — `ConfigBootstrapContext` заменяет `ConfigLoader` как composition root для manifests, artifacts, defaults и transforms; bootstrap и layout вызывают сервисы context напрямую; публичный `rewrite_odpm_json()` делегирует в `odpm_json_writer`. **`dev_project/config/loader.py` удалён**. `ConfigBootstrapContextWiringTests`, `BindDevelopingLinkTests`, `BindPlatformLinkTests`; bootstrap slice tests проверяют вызовы сервисов context; mocks `config._loader` убраны из тестов.
- **`dev_project/config/bootstrap_context.py` (C-6)** — `ConfigPaths`, `OdooConfBuilder` и `GitRepoCoordinator` подключены в `ConfigBootstrapContext`; `init_context` алиасит `config._paths` / `_odoo_conf` / `_git_repos` из context; `layout` использует `ctx.paths` и `ctx.odoo_conf`; `GitRepoCoordinator` получает injected `paths` и callback `bind_platform_link`. Тест host-services в `ConfigBootstrapContextWiringTests`; mocks `config._git_repos` убраны из `test_git_repos`.
- **`dev_project/project_env/services/platform_sources.py`** — `PlatformSourcesService` вынесен из `CreateProjectEnvironment`: `download_odoo_nightly_build`; `SystemChecker.check_file_system` подключает nightly download для server-сценария. Git clone platform для developer — в prepare `git.materialize` через `materialize_git_repos`. `PlatformSourcesServiceTests` в `test_project_env_links`.
- **`dev_project/project_env/services/platform_sources.py` (R-1)** — удалён неиспользуемый `download_odoo_repository` (clone с жёстким `ODOO_GIT_LINK`, без production callers); используйте `get_platform_sources` или `download_odoo_nightly_build`.
- **`dev_project/project_env/services/vscode_configurator.py`** — `VscodeConfigurator` вынесен из `ProjectTemplates`: граница VS Code; `RuntimeCoordinator.configure_vscode` вызывает сервис напрямую. `VscodeDebuggerMappingsTests` бьют сервис напрямую.
- **`dev_project/project_env/services/ci_image_build.py`** — `CiImageBuildService` вынесена оркестрация CI image build поверх `CiImageBuilder`; `RuntimeCoordinator.handle_build_image` вызывает сервис напрямую. `CiImageBuildServiceTests` в `test_project_env_modules`; pipeline tests патчат `CiImageBuildService`.
- **`dev_project/project_env/services/docker_base_image.py`** — `BaseImageService` вынесена оркестрация base image поверх `BaseImageBuilder`; `SystemChecker.check_docker` и `CiImageBuilder.build_ci_image` вызывают сервис напрямую. `BaseImageServiceTests` в `test_project_env_modules`; `test_phase2_infra` патчит `BaseImageService`.
- **`dev_project/project_env/environment.py` (E-5)** — `CreateProjectEnvironment` ужат до prepare wiring (`templates`, `compose_generator`, `links`, `mapped_folders`, attach system checker); runtime delegates удалены. Post-prepare runtime — в `RuntimeCoordinator` и `project_env.services`.
- **`dev_project/runtime_coordinator.py` (E-6)** — `RuntimeCoordinator` владеет post-prepare runtime (CI build, VS Code, compose up) через `run_after_prepare`; `OdpmPipeline` делегирует через тонкие обёртки. `RuntimeCoordinatorPolicyTests` и `RuntimeCoordinatorComposeTests` в `test_odpm_pipeline`; orchestration pipeline < 150 LOC.
- **P2 cleanup** — `RuntimeProjectServicesProtocol` удалён; phase-функции bootstrap перенесены в `config/bootstrap_phases.py` (`bootstrap.py` <100 LOC); server nightly через `PlatformSourcesService`; bullets E-1…E-4 в CHANGELOG исправлены.
- **`dev_project/check_system.py` (R-2)** — clone platform для developer выполняется только в prepare `git.materialize` (`materialize_git_repos`); init `check_file_system` лишь проверяет и логирует, если repo ещё не готов. Обновлены `test_phase2_infra` и `test_prepare_context`.
- **`dev_project/check_system.py` (R-3)** — nightly download platform в server-сценарии через `stdin_is_interactive` / `prompt_input`; в неинтерактивном режиме fail-fast с `NON_INTERACTIVE_SERVER_PLATFORM_MISSING` вместо блокировки на `input()`. Обновлены README EN+RU (server / non-interactive).
- **Политика CI (R-4)** — в README EN+RU добавлена **матрица CI**: `compose-smoke` (minimal fixture [`tests/fixtures/minimal_odpm_project/`](tests/fixtures/minimal_odpm_project/)) — gate на merge в PR; full `golden-path` — opt-in (nightly, `workflow_dispatch`, label `run-docker`, secret `ODPM_GOLDEN_PATH_PROJECT`). Комментарии для maintainers в `.github/workflows/ci-docker.yml`; обновлён `goals_ru.md` #5; синхронизированы `docs/smoke-4.0-checklist.md` и baseline post-audit plan. Задокументировано **634** passed.
- **`dev_project/host/cli/` (R-5)** — монолитный `parse_args.py` разбит на модули (`args_common`, `args_init`, `args_db`, `args_plan`, `args_compose`, `args_scaffold`); `parse_args.py` — тонкий facade (`build_arg_parser`, `parse_args`, `parse_cli_args`). Поведение CLI без изменений; порядок флагов в `--help` сохранён через явный порядок регистрации в `args_common`.

---

## [4.1.0] — 6 июня 2026 г.

Небольшой релиз, завершающий раскладку пакетов, начатую в 4.0: **root-shim модули удалены**. Используйте канонические пути под `dev_project.prepare`, `dev_project.plan`, `dev_project.compose` и `dev_project.host`.

### Критические изменения (несовместимость с 4.0 shims)

- **Удалены root-shim модули.** Следующие пути импорта больше не существуют; см. таблицу в README **Миграция импортов 4.0→4.1** и раздел Migration Guide ниже:
  - `dev_project.prepare_registry` → `dev_project.prepare`
  - `dev_project.plan_*` → `dev_project.plan.*`
  - `dev_project.compose_*`, `start_command` → `dev_project.compose.*`
  - `dev_project.host_*`, `host_cli/*` → `dev_project.host.*` / `dev_project.host.cli.*`
  - `dev_project.project_env.compose` → `dev_project.compose.generator.ComposeGenerator`
  - `dev_project.inside_docker_app.cli_params`, `parse_args` — удалены; checker использует `inside_docker_app.params`, host CLI — `dev_project.host.cli.*`
- **`DeprecationWarning` при import shim больше не выдаётся** — устаревшие импорты завершатся `ModuleNotFoundError`.

### Изменено

- **Production и тесты — только канонические импорты.** `ComposeGenerator` импортируется из `compose.generator`; обновление compose-шаблона — через `project_dir_manager.template_needs_upgrade`.
- **Имена CLI-флагов checker в контейнере** — модуль `dev_project.inside_docker_app.params` (без зависимости от host-пакетов).
- **590 тестов** в `unittest discover` (7 skipped — opt-in Docker integration); тесты deprecation и дублирующие shim smoke удалены.

### Migration Guide (4.0 → 4.1)

Если вы уже перевели импорты, когда shims в 4.0 выдавали `DeprecationWarning`, **дополнительных действий не требуется**.

1. **Замените оставшиеся root-shim импорты** в своих скриптах, CI и форках — по таблице в README **Миграция импортов 4.0→4.1**.
2. **Пример замены:**
   ```python
   # Было (shim 4.0 — удалён в 4.1)
   from dev_project.prepare_registry import make_prepare_context
   from dev_project.host_cli.args import OdpmCliArgs

   # Стало (4.1)
   from dev_project.prepare import make_prepare_context
   from dev_project.host.cli.args import OdpmCliArgs
   ```
3. **Перезапустите тесты расширений**; `@patch` должен указывать на канонический модуль (например `dev_project.compose.generator.template_needs_upgrade`).

---

## [4.0.0] — 6 июня 2026 г.

Четвёртая версия — это **крупное обновление архитектуры**, а не новый продукт с другой целью. Задача odpm остаётся прежней: по манифесту проекта воспроизвести рабочее окружение Odoo на любой машине. Изменился способ, которым это делается: вместо одного длинного сценария в `odpm.py` появился управляемый pipeline, типизированный контракт между хостом и контейнером, три режима использования, фиксация git-зависимостей и возможность установки через pip.

### Критические изменения (несовместимость с 3.x)

**Удалены устаревшие модули и пути импорта на стороне хоста.** Раньше конфигурация и окружение проекта жили в файлах `host_config.py`, `host_project_env.py`, `handle_odoo_project_git_link.py`, `host_start_string_builder.py`, а точкой входа контейнера был `inside_docker_app/main.py`. В версии 4.0 эти файлы удалены. Если у вас есть собственные скрипты, импортирующие их, перейдите на модули `dev_project.config`, `dev_project.git` и `dev_project.project_env`.

**Конфигурация контейнера передаётся только через файл.** Раньше настройки кодировались в base64 и вставлялись в длинную shell-команду в `docker-compose.yml`. Теперь odpm записывает JSON в `.odpm/runtime/config.json`, compose монтирует этот файл в контейнер, а переменная окружения `ODPM_CONFIG_PATH` указывает путь к нему. Переменная `ODPM_CONFIG_B64` больше не используется.

**Команда запуска Odoo в compose оформлена как exec-список**, а не как одна строка `bash -c '…'`. Стандартный путь — `python3 -m dev_project.inside_docker_app.run_odoo`. Это упрощает отладку и убирает хрупкие конструкции с вложенными кавычками.

**Удалён флаг `--pip-install`.** Устанавливать Python-пакеты «с хоста одной командой» больше нельзя: зависимости задаются в `odpm.json` (поле `requirements_txt`) и подтягиваются при старте контейнера вместе с транзитивными требованиями из графа зависимостей.

**Удалены `Config.config_dict` и связанные с ним устаревшие методы** на стороне хоста. Конфигурация собирается из типизированных «срезов» (настройки пользователя, настройки проекта, параметры Docker).

**Из шаблона docker-compose убраны старые плейсхолдеры:** `{START_STRING}`, `{MAPPED_VOLUMES}`, `{DEBUGGER_PORT_MAP}`, а также встроенный блок `healthcheck`. Если в каталоге проекта остались старые шаблоны, odpm при обнаружении устаревших маркеров переименует их в `deprecated_*` и предупредит в логе.

**Pre-commit в контейнере** запускается модулем `python3 -m dev_project.inside_docker_app.run_pre_commit`, а не оболочкой `/bin/bash -c`.

### Что добавлено

#### Оркестрация и структура кода

На хосте появился **`OdpmPipeline`** — единая точка, которая загружает конфигурацию, при необходимости показывает план действий, выполняет подготовку файлов проекта и запускает compose. Сам этап подготовки (git, шаблоны, runtime-конфиг, генерация compose) вынесен в **`ProjectMaterializer`**, чтобы его можно было отделить от запуска контейнеров и от режима «только показать, что будет сделано».

Класс **`Config`** перестал быть монолитом на сотни строк: загрузка разбита на фазы bootstrap, настройки пользователя и проекта хранятся в отдельных typed-состояниях. Для read-only доступа к путям и политике добавлен **`HostProjectContext`**, для параметров compose во время выполнения — **`HostRuntimeState`**.

Host больше **не меняет глобальную рабочую директорию процесса** (`os.chdir`): все subprocess вызываются с явным `cwd=`. Ошибки оформлены иерархией исключений вместо разрозненных `sys.exit`.

#### Контракт «хост — контейнер»

Введён **`ContainerConfig` версии 1** — типизированное описание того, что контейнеру нужно знать при старте, с JSON-схемой и проверкой средствами стандартной библиотеки Python. Старый формат без `schema_version` по-прежнему читается (миграция с legacy v0).

Команда Odoo в compose собирается через **`ComposeServiceBuilder`** и **`StartCommand`** — структурированный список аргументов, а не склеенная shell-строка.

#### Три сценария использования

Параметр **`ODPM_SCENARIO`** в файле `.env` выбирает режим работы; поведение задаёт **`ScenarioPolicy`**:

- **`developer`** — локальная разработка: отладчик debugpy, режим `--dev` Odoo из `user_settings.json`, виртуальное окружение пересоздаётся при изменении lock (режим `fresh`).
- **`server`** — запуск как сервис: без debugpy, PostgreSQL на хосте слушает только localhost; параметр `dev_mode` игнорируется с предупреждением.
- **`ci`** — сборка и запуск на CI: исходники и venv «запекаются» в образ, bind-mount исходников Odoo не используется, доступна команда **`odpm --build-image`**.

Явно разделены **`HOST_USER`** (пользователь на машине, где крутится Docker) и **`CONTAINER_USER`** (пользователь внутри контейнера Odoo).

Для режима разработки с флагами `reload` или `all` в `dev_mode` odpm **автоматически добавляет пакет `inotify`** в требования Python, чтобы работала перезагрузка кода.

#### Git-зависимости и воспроизводимость

Появился файл **`.odpm/deps.lock.json`**: в нём фиксируются коммиты git-репозиториев (платформа Odoo, разрабатываемый проект, полный граф зависимостей). Команда **`odpm --update-lock`** пересчитывает lock и сохраняет его; **`odpm --no-git-update`**, наоборот, пропускает обновление git и полезна в офлайн-сценариях.

Механизм **`use_oca_dependencies`** (по умолчанию выключен) расширен: читаются `oca_dependencies.txt` и вложенные `odpm.json` в корнях зависимостей, строится транзитивный граф; в сценарии CI несовместимость версий Odoo/Python приводит к ошибке, в developer — к предупреждению.

#### Установка и удобство разработчика

odpm можно **установить через pip** — в PATH появится команда `odpm`. По-прежнему поддерживается «legacy»-режим: скопировать `odpm.py` и каталог `dev_project` из репозитория.

**План (dry-run):** команда **`odpm plan`** показывает шаги prepare и runtime, которые выполнились бы при обычном запуске, без git materialize, записи runtime-конфига и корневого compose и без `docker compose up`. Устаревший alias **`--plan`** сохранён. У каждого шага — исход (`run`, `update`, `noop`, `skip`) и причина; для `compose.up` предсказывается, понадобится ли `--force-recreate` (probe локального stack, отключается `--plan-no-docker`). Флаги: `--plan-show-diff` (unified diff для runtime config, compose, dockerignore), `--plan-format json` (вывод в stdout для скриптов), `--plan-strict` (ненулевой код выхода, если обязательные шаги изменят состояние). Таблица идёт в лог, JSON — в stdout. В режиме plan шаблоны в `.odpm/` не обновляются (обычный запуск `odpm` по-прежнему их синхронизирует). Без `--plan-no-docker` odpm может проверить локальный compose stack для предсказания `compose.up`.

Добавлен **режим без интерактивного ввода** для CI и скриптов: если stdin не привязан к терминалу, odpm не задаёт вопросов через `input()`.

Шаблон **`.dockerignore`** хранится в `.odpm/dockerignore` и при каждом запуске копируется в корень проекта; править нужно шаблон, а не сгенерированный файл в корне.

#### Декомпозиция модулей

- **Хост:** пакет `git/` (`GitRepoCoordinator`, операции, deps lock), пакет `project_env/` (шаблоны, compose, CI-образ, ссылки, volume mapper, symlink manager).
- **Контейнер:** пакет `odoo_checker/` (БД, admin, i18n, SQL), `run_odoo`, `run_pre_commit`, library-only `container_bootstrap`.
- **Сборка CI-образа** — `Dockerfile.ci`, baked runtime config в build context, `odpm --build-image` (только сценарий ci).

#### Качество и проверки

- **597 тестов** в `unittest discover` (по умолчанию 7 opt-in Docker integration tests пропускаются).
- **Plan-safe setup** — `odpm plan` загружает конфигурацию без обновления шаблонов в `.odpm/`; обычный запуск по-прежнему синхронизирует шаблоны проекта при старте.
- **Восстановление устаревшего odoo.conf** — `odpm --skip-start` пересоздаёт `odoo.conf`, если в нём нет настроек подключения к БД Docker (например после апгрейда с layout без `db_host`).
- **Пакет `dev_project/prepare/`** — реестр prepare-фазы вынесен из монолитного `prepare_registry.py`; shim сохраняет существующие импорты и patch-пути в тестах.
- **Пакет `dev_project/host/`** — host context, runtime, user `.env` и CLI (`host/cli/`); legacy-пути `host_cli/` и `host_*.py` сохранены как shims.
- **Пакет `dev_project/compose/`** — compose service builder, start command, YAML render, generator и runtime helpers; legacy-пути `compose_*.py`, `start_command.py` и `project_env.compose` сохранены как shims.
- **Пакет `dev_project/plan/`** — plan core, planner, CLI, formatters, diffs и compose/runtime preview; legacy-пути `plan_*.py` сохранены как shims.
- **`OdpmCliArgs` typed CLI** — frozen dataclass с bridge `from_namespace` и `parse_cli_args()`; host pipeline (`OdpmPipeline`, prepare/plan/config) использует `OdpmCliArgs` целиком; `Namespace` остаётся только в `parse_args()` и container dispatch shim.
- **Нативный subcommand `odpm plan`** — общий argparse parent parser; `odpm plan --skip-start` парсится без rewrite argv; глобальный `--plan` остаётся deprecated alias с предупреждением.
- **GitHub Actions CI** (`.github/workflows/ci.yml`) — unit-suite при каждом push/PR в `4.0-beta` и `main` (Python 3.10 и 3.12); повторный запуск вручную — через **workflow_dispatch**.
- **GitHub Actions Docker CI** (`.github/workflows/ci-docker.yml`) — compose smoke при каждом push/PR (`odpm --skip-start` на minimal fixture + `docker compose config`); full golden-path — nightly, **workflow_dispatch** или label PR `run-docker`.
- **Opt-in Docker integration tests:** сборка CI-образа, golden-path compose + HTTP 200 (`ODPM_RUN_DOCKER_INTEGRATION=1`).
- **Скрипты:** `scripts/verify_ci_scenario.sh`, `scripts/run_compose_smoke_test.sh`, `scripts/run_golden_path_test.sh`, `scripts/verify_dev_mode_flags.sh`, `scripts/verify_dev_mode_autoreload.sh`.

### Что изменилось по сравнению с 3.x

- Runtime-конфигурация записывается в `.odpm/runtime/config.json` на хосте (developer/server) или запекается в CI-образ.
- Git materialization и обработка build-date платформы сосредоточены в **`GitRepoCoordinator`**.
- Разрешение зависимостей — один проход BFS через `DependencyMaterializer` и `dependency_resolver.py`.
- Compose stack может стартовать **без `--force-recreate`**, если текущий stack уже здоров (`compose/runtime`).
- Устаревшие артефакты проекта (`config.json`, старые маркеры compose/dockerfile) переименовываются в `deprecated_*` с предупреждением.
- Единое host-логирование в `dev_project.logging` (container re-export shim временно сохранён).
- **Освобождение портов в developer отделено от `check_system`.** Prepare-шаг `docker.ports.release` всегда выполняется в developer-сценарии перед compose и останавливает контейнеры на портах odoo/debugger/postgres/gevent; `docker.engine.check` (beginner-проверки git/docker) остаётся за флагом `check_system`.
- **Production-импорты переведены на канонические пути.** `ProjectMaterializer`, `OdpmPlanner`, `prepare/execute` и `plan/runtime_preview` используют `dev_project.prepare`, `dev_project.git.deps_lock_manager` и `dev_project.plan.compose_preview` вместо root-shim `prepare_registry`, `plan_compose_preview` и `plan_runtime_preview`.
- **Unit-тесты патчат канонические модули.** `@patch` переведены с root-shim (`prepare_registry`, `compose_runtime`, `plan_format`, …) на `dev_project.compose.*`, `dev_project.plan.*`, `dev_project.prepare.*` и `dev_project.config.payload`; связанные call site в compose/plan/prepare больше не ходят через self-shim.
- **Preview-слой plan унифицирован.** `preview_runtime_config_text` и `prepare_runtime_config_for_compose_preview` в `plan/compose_preview.py`; `plan/preview.py` re-export compose/runtime preview helpers. `prepare/steps_compose.py` и `prepare/runtime.py` импортируют plan/compose напрямую, без `prepare_registry` в `prepare/`.
- **`SystemCheckPolicy` централизует gating проверок.** Модуль `dev_project/system_check_policy.py` задаёт `beginner_git`, `beginner_docker`, `developer_port_release`, `compose_validate` и `file_system_on_init`; `SystemChecker`, prepare docker steps и pipeline setup читают policy вместо разрозненных проверок `check_system`/scenario.
- **Root-shim импорты выдают `DeprecationWarning`.** Backward-compatible модули (`prepare_registry`, `plan_*`, `compose_*`, `host_*`, `host_cli/*`, `inside_docker_app/cli_params`, `inside_docker_app/parse_args`, `project_env.compose`) предупреждают при import с указанием канонического пути; см. README **Миграция импортов 4.0→4.1**. Shims будут удалены в 4.1.0.
- **`PrepareContext` injectит prepare-сервисы.** `ProjectTemplates`, `ComposeGenerator` и `ProjectLinks` создаются в `make_prepare_context` из `CreateProjectEnvironment` (или для plan-only/mock env).
- **Prepare steps вызывают inject-сервисы напрямую.** Template, compose и project steps выполняются через `ctx.templates`, `ctx.compose_generator` и `ctx.links`; compose preview читает volume map и generator из того же context. Git checkout через `ctx.links`.
- **`CreateProjectEnvironment` только runtime; protocols split.** Prepare-операции на `ProjectTemplates`, `ComposeGenerator` и `ProjectLinks`; `CreateProjectEnvironment` реализует только `RuntimeProjectServicesProtocol` (`PrepareProjectServicesProtocol` описывает prepare surface). Prepare-делегаты удалены из `CreateProjectEnvironment`.

  > **Примечание (4.2):** `RuntimeProjectServicesProtocol` удалён; runtime — в `project_env.services` + `RuntimeCoordinator`. `PrepareProjectServicesProtocol` остаётся в `dev_project.protocols`. См. [Unreleased] P2 cleanup.

### Исправлено

- **`check_system: false` больше не пропускает освобождение портов.** Регрессия после plan-safe docker check: занятые порты (например PostgreSQL на 5432) приводили к ошибке bind при переключении между odpm-проектами с отключёнными проверками.
- **Ошибки subprocess больше не игнорируются на обязательных командах.** Добавлены `SubprocessError` и `run_or_raise()`; system checks и probe base image завершаются явной ошибкой; сбой `docker container ls` даёт `SystemCheckError` при освобождении портов.

### Что удалено

Флаг `--pip-install`, передача конфигурации через base64, удалённые shims (см. выше), healthcheck в шаблоне compose по умолчанию. Из документированной модели 4.0 убран отдельный глобальный путь **`ODOO_SRC_DIR`** в `.env` — платформа Odoo управляется через каталог проектов `ODOO_PROJECTS_DIR`.

### Как перейти с версии 3.x на 4.0

1. **Установите odpm 4.0.** Нужен Python 3.10 или новее; на дистрибутивах с PEP 668 (защита системного Python) удобнее venv или `pipx`. Предпочтительный способ:
   ```bash
   pip install /путь/к/клону/odpm
   # или editable для разработки самого odpm:
   pip install -e /путь/к/клону/odpm
   odpm --version
   ```
   Альтернатива — скопировать `odpm.py` и каталог `dev_project` с ветки `4.0-beta`.

2. **Перегенерируйте файлы проекта**, находясь в каталоге окружения odpm:
   ```bash
   odpm --skip-start
   ```
   Так обновятся Dockerfile, compose, runtime-конфиг и связанные шаблоны без немедленного старта контейнеров.

3. **Откройте сгенерированный `docker-compose.yml`** и убедитесь, что команда Odoo — exec-список с `run_odoo`, задан `ODPM_CONFIG_PATH=/run/odpm/config.json` и read-only mount файла `.odpm/runtime/config.json`, нет старых плейсхолдеров вроде `{START_STRING}`.

4. **Проверьте свои скрипты** на импорты удалённых модулей.

5. **Перенесите Python-зависимости** в `odpm.json` → `requirements_txt`. Флаг `--pip-install` больше не работает.

6. **Для CI:** установите `ODPM_SCENARIO=ci`, выполните `odpm --build-image`, при изменении git-зависимостей — `odpm --update-lock` и закоммитьте `.odpm/deps.lock.json`.

7. **Для команды с фиксированными версиями git-репозиториев** один раз выполните `--update-lock` и добавьте lock-файл в систему контроля версий.

Английская версия: [CHANGELOG.md](CHANGELOG.md).

---

## [3.0.0] — 11 января 2023 г.

Запись ниже составлена **задним числом** по ветке `3.0` и истории git: отдельный CHANGELOG для третьей версии раньше не вёлся. Линия 3.x развивалась до весны 2026 года; здесь описано состояние, которое пользователи 3.x фактически получали перед переходом на 4.0.

### Что такое odpm 3.0

Третья версия — это инструмент для **локальной разработки на Odoo в Docker**. Пользователь создаёт каталог окружения, указывает ссылку на репозиторий разрабатываемого проекта (или локальный путь), и odpm автоматически готовит машину: клонирует Odoo и зависимости, собирает образ, генерирует `docker-compose.yml`, настраивает отладчик в VS Code и запускает Odoo. Главная идея уже была заложена: **достаточно файла `odpm.json` в репозитории проекта**, чтобы на другой машине воспроизвести то же окружение.

### Как это было устроено внутри

Архитектура 3.0 — **монолитная и процедурная**. Весь сценарий подготовки шёл из `odpm.py` подряд: создание конфигурации, маппинг томов, генерация Dockerfile и compose, checkout зависимостей, настройка VS Code — затем смена рабочей директории процесса и вызов `docker compose up` через `os.system`, всегда с `--force-recreate`.

Конфигурация для контейнера сериализовалась в JSON, кодировалась в base64 и **вставлялась в одну длинную shell-команду** в шаблоне compose (`StartStringBuilder`). Внутри контейнера точка входа декодировала base64 и передавала словарь в проверку виртуального окружения и в монолитный модуль `check_odoo.py` (работа с БД, backup, admin, SQL, переводы).

В репозитории odpm было **29 модулей Python** и **не было автоматических тестов**. Два сценария в `.env`: **`developer`** (по умолчанию) и **`server`** (ограничение доступа к PostgreSQL и отключение отладчика на уровне compose). Отдельного сценария **CI** с «запечённым» окружением в образе не существовало.

### Что умело odpm 3.0 (функции)

**Инициализация проекта:** флаг `--init` с git-URL, SSH или `file://`; `--branch` для ветки разрабатываемого репозитория; параметры создания `odpm.json` (версия Odoo, ссылка на форк платформы, Python, дистрибутив Linux, PostgreSQL, список pip-пакетов).

**Docker и окружение:** автогенерация Dockerfile под Debian (и экспериментально Ubuntu); compose с PostgreSQL и bind-томом для данных; интерактивный опрос при первом создании `.env` (порты, каталог бэкапов, каталог клонов git, SSH-ключ); проверки наличия git, Docker, compose, свободного места и занятых портов.

**Git и зависимости:** клонирование и обновление платформы Odoo, developing-проекта и списка `dependencies` из `odpm.json`; checkout платформы на дату nightly-сборки (`--odoo-build-date`); экспериментальная подгрузка репозиториев из `oca_dependencies.txt`; экспериментальные симлинки модулей в `odoo/addons` для IDE; сканирование Python-зависимостей из манифестов модулей Odoo.

**Работа с Odoo из командной строки:** создание и обновление БД (`-d`, `-i`, `-u`), тесты модулей (`-t`, `--screencasts`), проброс аргументов odoo-bin (`--odoo-bin`), subcommand `scaffold` для генерации модуля; резервное копирование и восстановление БД, список баз, смена пароля администратора, выполнение SQL из настроек, экспорт po/pot, обновление переводов, запуск pre-commit; ожидание готовности PostgreSQL; поддержка Odoo вплоть до **19.0**.

**Python:** установка пакетов с хоста через **`--pip-install`**; виртуальное окружение в контейнере обновлялось при старте.

**IDE и документация:** генерация конфигурации VS Code для подключения debugpy; README на русском и английском; gettext-переводы интерфейса odpm.

### Ограничения 3.0 (устранены в 4.0)

Не было lock-файла git-зависимостей, режима «не трогать git», команды «показать план без изменений», pip-пакета, типизированного контракта host↔container, сценария CI с образом «всё внутри», автоматического набора регрессионных тестов в репозитории odpm. Передача настроек через base64 и shell в compose затрудняла отладку и сопровождение — это и стало главным мотивом архитектурного переписывания в версии 4.0.

---

## [2.0.0] и ранее

Ранние этапы (ветки `2.0`, `2.5`) описаны в истории git: переход от `config.json` к `odpm.json`, появление Docker-based workflow и первых сценариев автоматизации окружения Odoo.
