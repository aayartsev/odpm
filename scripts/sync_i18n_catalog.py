#!/usr/bin/env python3
"""Regenerate dev_project i18n catalogs from the embedded message table."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.plan_l10n_ru_batch import PLAN_L10N_RU  # noqa: E402

I18N_DIR = ROOT / "dev_project" / "i18n"
RU_PO = I18N_DIR / "ru_RU" / "LC_MESSAGES" / "main.po"
RU_MO = I18N_DIR / "ru_RU" / "LC_MESSAGES" / "main.mo"
EN_US_PO = I18N_DIR / "en_US" / "LC_MESSAGES" / "main.po"

# msgid (English) -> msgstr (Russian). Keep sorted by msgid for review.
RU_MESSAGES: dict[str, str] = {
    "odpm build is only allowed when ODPM_SCENARIO=ci in .env": (
        "odpm build доступен только при ODPM_SCENARIO=ci в .env"
    ),
    "--sync-manifest-locks is only supported in developer scenario; "
    "manifest locks.git unchanged": (
        "--sync-manifest-locks поддерживается только в developer-сценарии; "
        "manifest locks.git не изменён"
    ),
    "--sync-manifest-locks requires --update-lock": (
        "--sync-manifest-locks требует --update-lock"
    ),
    "--update-lock cannot be used together with --no-git-update": (
        "Нельзя использовать --update-lock вместе с --no-git-update"
    ),
    "--no-git-update requires an existing bare mirror at {PATH}": (
        "--no-git-update требует существующее bare-зеркало в {PATH}"
    ),
    "--no-git-update requires an existing bare mirror at {PATH} "
    "or a matching classic clone to seed from": (
        "--no-git-update требует существующее bare-зеркало в {PATH} "
        "или подходящий classic-клон для посева"
    ),
    "--no-git-update: commit {COMMIT} not found in "
    "bare mirror or classic clone": (
        "--no-git-update: коммит {COMMIT} не найден в "
        "bare-зеркале или classic-клоне"
    ),
    "--no-git-update: commit {COMMIT} not found in "
    "bare mirror {PATH}": (
        "--no-git-update: коммит {COMMIT} не найден в "
        "bare-зеркале {PATH}"
    ),
    "--no-git-update: cannot resolve odoo_build_date from "
    "local bare/classic history: {ERROR}": (
        "--no-git-update: не удалось разрешить odoo_build_date из "
        "локальной истории bare/classic: {ERROR}"
    ),
    "Commit {COMMIT} was not fetched into bare mirror {PATH} "
    "(exit {CODE})": (
        "Коммит {COMMIT} не получен в bare-зеркало {PATH} "
        "(код выхода {CODE})"
    ),
    "--no-git-update requires an existing worktree at {PATH}": (
        "--no-git-update требует существующее worktree в {PATH}"
    ),
    "--no-git-update: worktree at {PATH} is on {HAVE}, "
    "expected {WANT}; refuse to recreate": (
        "--no-git-update: worktree в {PATH} на коммите {HAVE}, "
        "ожидался {WANT}; пересоздание запрещено"
    ),
    "--no-git-update: worktree path exists but is not a git "
    "worktree: {PATH}": (
        "--no-git-update: путь {PATH} существует, но это не git worktree"
    ),
    "Cannot derive repository key from empty relative_path": (
        "Не удалось получить ключ репозитория из пустого relative_path"
    ),
    "Unsafe project directory name for git worktree tenant id: {NAME!r}. "
    "Use only letters, digits, dot, underscore, hyphen.": (
        "Небезопасное имя каталога проекта для id тенанта git worktree: {NAME!r}. "
        "Допустимы только буквы, цифры, точка, подчёркивание и дефис."
    ),
    "worktree_tenant is not set on git link": (
        "На git-ссылке не задан worktree_tenant"
    ),
    "-i/-u module list must contain at least one module name "
    "(comma-separated, e.g. sale,crm)": (
        "Список модулей для -i/-u должен содержать хотя бы одно имя модуля "
        "(через запятую, например sale,crm)"
    ),
    ' "config.json" is deprecated. Please read documentation': (
        ' Файл с параметрами "config.json" является устаревшим. '
        "Пожалуйста обратитесь к документации "
    ),
    "Action   Required  ID                    Reason": (
        "Действие  Обязат.   ID                    Причина"
    ),
    "Applying git dependency lock from manifest locks.git in odpm.json": (
        "Применение git lock из manifest locks.git в odpm.json"
    ),
    "Applying git dependency lock from {PATH}": (
        "Применение git lock из {PATH}"
    ),
    "Loaded git dependency lock from manifest locks.git": (
        "Загружен git lock зависимостей из manifest locks.git"
    ),
    "Local plugin module not found: {PATH}": (
        "Локальный модуль плагина не найден: {PATH}"
    ),
    "Local plugin path escapes .odpm/plugins: {NAME!r}": (
        "Путь локального плагина выходит за пределы .odpm/plugins: {NAME!r}"
    ),
    "Cannot connect to the Docker daemon. Is the docker daemon running?": (
        "Не удалось выполнить подключение к службе Docker. "
        "Проверьте запущена ли она."
    ),
    "Cannot create dir, {dir_path}, please check it": (
        "Не удалось создать каталог, {dir_path}, пожалуйста проверьте его."
    ),
    "Cannot get docker-compose info, did you install it?": (
        "Не удалось получить информацию о Docker Compose. "
        "Проверьте установлен ли он."
    ),
    "Cannot list Docker containers: {DETAILS}": (
        "Не удалось получить список контейнеров Docker: {DETAILS}"
    ),
    "Cannot load local plugin module: {PATH}": (
        "Не удалось загрузить локальный модуль плагина: {PATH}"
    ),
    "Cannot read docker-compose.yml at {PATH}: {ERROR}": (
        "Не удалось прочитать docker-compose.yml ({PATH}): {ERROR}"
    ),
    "Blocking database configuration drift detected; resolve before starting containers.": (
        "Обнаружен блокирующий дрейф конфигурации БД; устраните его перед запуском контейнеров."
    ),
    "Blocking database configuration drift remains after resolution: {KINDS}": (
        "После разрешения дрейфа остаётся блокирующий дрейф конфигурации БД: {KINDS}"
    ),
    "(none)": "(нет)",
    "--remote-db is required for odpm database pull.": (
        "Для odpm database pull требуется --remote-db."
    ),
    "--url is required for odpm database pull.": (
        "Для odpm database pull требуется --url."
    ),
    "Invalid --remote-db {DB}: database name must be a single path segment.": (
        "Некорректный --remote-db {DB}: имя базы должно быть одним сегментом пути."
    ),
    "Invalid --remote-db {DB}: database name must not contain "
    "path separators or null bytes.": (
        "Некорректный --remote-db {DB}: имя базы не должно содержать "
        "разделители пути или нулевые байты."
    ),
    "Refusing to write backup outside BACKUP_DIR ({DIR}): {PATH}": (
        "Отказ записать backup вне BACKUP_DIR ({DIR}): {PATH}"
    ),
    "Authentication succeeded; remote accepted the backup request for {DB}.": (
        "Аутентификация успешна; удалённый сервер принял запрос backup для {DB}."
    ),
    "BACKUP_DIR is not set; configure it in the project .env file.": (
        "BACKUP_DIR не задан; настройте его в .env проекта."
    ),
    "Backup archive not found: {PATH}": (
        "Архив backup не найден: {PATH}"
    ),
    "Backup looks invalid (HTML response): {PATH}": (
        "Backup выглядит некорректно (ответ HTML): {PATH}"
    ),
    "Backup looks invalid (not a zip archive): {PATH}": (
        "Backup выглядит некорректно (не zip-архив): {PATH}"
    ),
    "Cannot determine developing project source. Set \"developing_project\" in "
    "odpm.json, run from an odpm project directory, or use "
    '"{PROJECT_NAME} {INIT_PARAM}".': (
        "Не удалось определить источник разрабатываемого проекта. Задайте "
        '"developing_project" в odpm.json, запускайте из каталога odpm-проекта '
        'или используйте "{PROJECT_NAME} {INIT_PARAM}".'
    ),
    "Checking remote databases at {URL} …": (
        "Проверка удалённых баз на {URL} …"
    ),
    "Could not list remote databases ({DETAIL}); continuing with the backup request.": (
        "Не удалось получить список удалённых баз ({DETAIL}); продолжаем запрос backup."
    ),
    "Download progress: {MIB:.1f} MiB.": (
        "Прогресс загрузки: {MIB:.1f} МиБ."
    ),
    "Download progress: {PCT}% ({MIB:.1f} MiB).": (
        "Прогресс загрузки: {PCT}% ({MIB:.1f} МиБ)."
    ),
    "Download started …": (
        "Загрузка началась …"
    ),
    "HTTP backup failed for {URL}: {DETAIL}": (
        "HTTP backup не удался для {URL}: {DETAIL}"
    ),
    "HTTP download failed with status {STATUS} for {URL}": (
        "HTTP-загрузка не удалась со статусом {STATUS} для {URL}"
    ),
    "HTTP download failed: {DETAIL}": (
        "HTTP-загрузка не удалась: {DETAIL}"
    ),
    "Remote backup saved as {NAME} under {DIR}.": (
        "Удалённый backup сохранён как {NAME} в {DIR}."
    ),
    "Remote database list failed with status {STATUS} for {URL}": (
        "Список удалённых баз не получен (статус {STATUS}) для {URL}"
    ),
    "Remote database list failed: {DETAIL}": (
        "Список удалённых баз не получен: {DETAIL}"
    ),
    "Remote database list returned invalid JSON from {URL}": (
        "Список удалённых баз вернул невалидный JSON с {URL}"
    ),
    "Remote database list returned unexpected payload from {URL}": (
        "Список удалённых баз вернул неожиданный ответ с {URL}"
    ),
    "Remote database {DB} found on {URL}.": (
        "Удалённая база {DB} найдена на {URL}."
    ),
    "Remote database {DB} was not found on {URL}. Available: {LIST}.": (
        "Удалённая база {DB} не найдена на {URL}. Доступны: {LIST}."
    ),
    "Requesting backup for database {DB} from {URL} "
    "(master password authentication) …": (
        "Запрос backup базы {DB} с {URL} (аутентификация master password) …"
    ),
    "Set {ENV} to the remote Odoo database manager master password "
    "(do not pass it on the command line).": (
        "Задайте {ENV} — master password менеджера баз удалённого Odoo "
        "(не передавайте его в командной строке)."
    ),
    "Canonical git pins: odpm.json locks.git; run --update-lock to "
    "refresh .odpm/deps.lock.json.": (
        "Канонические git-пины: locks.git в odpm.json; выполните --update-lock, "
        "чтобы обновить .odpm/deps.lock.json."
    ),
    "Bootstrapping PostgreSQL application role {ROLE} in single-user mode.": (
        "Создание роли приложения PostgreSQL {ROLE} в single-user режиме."
    ),
    "Accepted database drift: {KIND}": (
        "Принят дрейф конфигурации БД: {KIND}"
    ),
    "Application role {ROLE} present: {VALUE}": (
        "Роль приложения {ROLE} присутствует: {VALUE}"
    ),
    "Adopting current database configuration as baseline (no last_run snapshot yet).": (
        "Принимаем текущую конфигурацию БД как baseline (снимок last_run ещё не создан)."
    ),
    "Check database configuration drift against last_run snapshot": (
        "Проверить дрейф конфигурации БД относительно снимка last_run"
    ),
    "Compose service: {SERVICE}": (
        "Сервис compose: {SERVICE}"
    ),
    "Compose service {NAME} must be a mapping": (
        "Сервис compose {NAME} должен быть mapping"
    ),
    "Compose service {NAME} must define a non-empty image": (
        "Сервис compose {NAME} должен содержать непустой image"
    ),
    "Compose service {NAME} references undeclared network {NET}": (
        "Сервис compose {NAME} ссылается на необъявленную сеть {NET}"
    ),
    "Compose service {NAME}.environment list entries must be strings": (
        "Элементы списка environment сервиса compose {NAME} должны быть строками"
    ),
    "Compose service {NAME}.environment must be a list or mapping": (
        "environment сервиса compose {NAME} должен быть списком или mapping"
    ),
    "Compose service {NAME}.healthcheck must be a mapping": (
        "Поле healthcheck сервиса compose {NAME} должно быть mapping"
    ),
    "Compose service {NAME}.hostname must be a non-empty string": (
        "Поле hostname сервиса compose {NAME} должно быть непустой строкой"
    ),
    "Compose service {NAME}.pid must be a non-empty string": (
        "Поле pid сервиса compose {NAME} должно быть непустой строкой"
    ),
    "Compose service {NAME}.privileged must be a boolean": (
        "Поле privileged сервиса compose {NAME} должно быть boolean"
    ),
    "Compose service {NAME}.{FIELD} must be a list": (
        "Поле {FIELD} сервиса compose {NAME} должно быть списком"
    ),
    "Compose service {NAME}.tty must be a boolean": (
        "Поле tty сервиса compose {NAME} должно быть boolean"
    ),
    "Compose service {NAME}.user must be a non-empty string": (
        "Поле user сервиса compose {NAME} должно быть непустой строкой"
    ),
    "Configuration drift:": (
        "Дрейф конфигурации:"
    ),
    "Created {ENV_FILE} from environment variables and defaults (non-interactive mode).": (
        "Создан файл {ENV_FILE} из переменных окружения и значений по умолчанию "
        "(неинтерактивный режим)."
    ),
    "Created PostgreSQL application role {ROLE}.": (
        "Создана роль приложения PostgreSQL {ROLE}."
    ),
    "Data path: {PATH}": (
        "Каталог данных: {PATH}"
    ),
    "Database status": (
        "Состояние базы данных"
    ),
    "Database configuration drift requires confirmation in non-interactive mode. "
    "Drift kinds: {KINDS}. Use --accept-database-drift=KIND for each accepted drift.": (
        "Дрейф конфигурации БД требует подтверждения в неинтерактивном режиме. "
        "Типы дрейфа: {KINDS}. Используйте --accept-database-drift=KIND для каждого принятого дрейфа."
    ),
    "Database drift resolution aborted.": (
        "Разрешение дрейфа конфигурации БД отменено."
    ),
    "Did you install git?": "Вы установили git?",
    "Deploy marker must be a JSON object: {PATH}": (
        "Маркер деплоя должен быть JSON-объектом: {PATH}"
    ),
    "Deploy marker is missing developing_sha: {PATH}": (
        "В маркере деплоя нет developing_sha: {PATH}"
    ),
    "Deploy marker not found at {PATH}; pass --diff-base <sha|tag> "
    "for the first apply.": (
        "Маркер деплоя не найден: {PATH}; передайте --diff-base <sha|tag> "
        "для первого apply."
    ),
    "Developing project path is missing or not a directory; "
    "run a normal odpm prepare first.": (
        "Путь developing-проекта отсутствует или это не каталог; "
        "сначала выполните обычный odpm prepare."
    ),
    "Developing project is not a git repository: {PATH}": (
        "Developing-проект не является git-репозиторием: {PATH}"
    ),
    "Git ref {REF!r} is not available in {PATH} "
    "(fetch the base commit if this is a shallow clone).": (
        "Git-ссылка {REF!r} недоступна в {PATH} "
        "(для shallow clone сначала fetch базового коммита)."
    ),
    "git diff failed in {PATH}: {ERROR}": (
        "git diff завершился с ошибкой в {PATH}: {ERROR}"
    ),
    "No git diff baseline: set --diff-base, {ENV}, "
    "{CI_ENV}, or create {PATH} via odpm modules record-applied.": (
        "Нет baseline для git diff: задайте --diff-base, {ENV}, "
        "{CI_ENV} или создайте {PATH} через odpm modules record-applied."
    ),
    "ODPM_DIFF_BASE=@last-applied but deploy marker is missing "
    "at {PATH}.": (
        "ODPM_DIFF_BASE=@last-applied, но маркер деплоя отсутствует: {PATH}."
    ),
    'modules subcommand required: use "odpm modules diff" or '
    '"odpm modules record-applied".': (
        'Укажите подкоманду modules: "odpm modules diff" или '
        '"odpm modules record-applied".'
    ),
    "Project directory is not set.": (
        "Каталог проекта не задан."
    ),
    "Recorded developing SHA {SHA} in {PATH}.": (
        "Записан developing SHA {SHA} в {PATH}."
    ),
    "Could not load project recipes; listing builtins only.": (
        "Не удалось загрузить проектные рецепты; показаны только builtins."
    ),
    'Recipe name required: use "odpm run RECIPE" or "odpm run --list".': (
        'Укажите имя рецепта: "odpm run RECIPE" или "odpm run --list".'
    ),
    "Recipe {RECIPE} requires param {NAME}{HINT}.": (
        "Рецепту {RECIPE} нужен параметр {NAME}{HINT}."
    ),
    "Recipe {RECIPE} step failed (exit {CODE}): {ARGV}": (
        "Шаг рецепта {RECIPE} завершился с кодом {CODE}: {ARGV}"
    ),
    "Nested 'odpm run' is not allowed "
    "(ODPM_RECIPE_DEPTH={DEPTH}, max nesting 0).": (
        "Вложенный 'odpm run' запрещён "
        "(ODPM_RECIPE_DEPTH={DEPTH}, max nesting 0)."
    ),
    "Recipe nesting exceeds maximum depth {MAX}.": (
        "Вложенность рецептов превышает максимум {MAX}."
    ),
    "Recipe step argv must not be empty.": (
        "argv шага рецепта не должен быть пустым."
    ),
    "Recipe steps must not invoke 'odpm run' (recursion forbidden).": (
        "Шаги рецепта не должны вызывать 'odpm run' (рекурсия запрещена)."
    ),
    "Unknown recipe {NAME!r}. Known recipes: {KNOWN}.": (
        "Неизвестный рецепт {NAME!r}. Известные: {KNOWN}."
    ),
    "Recipe YAML missing name: {PATH}": (
        "В YAML рецепта нет name: {PATH}"
    ),
    "Recipe YAML root must be a mapping: {PATH}": (
        "Корень YAML рецепта должен быть mapping: {PATH}"
    ),
    "Invalid recipe YAML in {PATH}: {ERROR}": (
        "Некорректный YAML рецепта {PATH}: {ERROR}"
    ),
    "Recipe 'params' must be a mapping.": (
        "Поле 'params' рецепта должно быть mapping."
    ),
    "Recipe param {NAME!r} must be a mapping.": (
        "Параметр рецепта {NAME!r} должен быть mapping."
    ),
    "Recipe 'steps' must be a non-empty list.": (
        "Поле 'steps' рецепта должно быть непустым списком."
    ),
    "Recipe step {INDEX} must be a mapping with key 'odpm'.": (
        "Шаг рецепта {INDEX} должен быть mapping с ключом 'odpm'."
    ),
    "Recipe step {INDEX} 'odpm' must be a list of strings.": (
        "Шаг рецепта {INDEX} 'odpm' должен быть списком строк."
    ),
    "Recipe substitution unknown param {NAME!r}.": (
        "Подстановка рецепта: неизвестный param {NAME!r}."
    ),
    "Recipe substitution missing env {NAME!r}.": (
        "Подстановка рецепта: нет env {NAME!r}."
    ),
    "modules diff produced no step result.": (
        "modules diff не вернул результат шага."
    ),
    "modules diff step was skipped unexpectedly.": (
        "Шаг modules diff был неожиданно пропущен."
    ),
    "modules diff JSON parse failed: {ERROR}": (
        "Не удалось разобрать JSON modules diff: {ERROR}"
    ),
    "modules diff JSON must be an object.": (
        "JSON modules diff должен быть объектом."
    ),
    "dry-run skip: {ARGV}": (
        "dry-run skip: {ARGV}"
    ),
    "recipe step: {ARGV}": (
        "шаг рецепта: {ARGV}"
    ),
    "extensions.local must be a list of module names": (
        "extensions.local должен быть списком имён модулей"
    ),
    "Error checking PostgreSQL port: {DETAIL}": (
        "Ошибка при проверке порта PostgreSQL: {DETAIL}"
    ),
    "No database last_run snapshot yet; baseline will be adopted automatically on startup.": (
        "Снимок last_run для БД ещё не создан; baseline будет принят автоматически при запуске."
    ),
    "No manifest changes to apply.": (
        "Нет изменений манифеста для применения."
    ),
    "No PostgreSQL admin role is available for service {SERVICE}.": (
        "Нет доступной административной роли PostgreSQL для сервиса {SERVICE}."
    ),
    "PostgreSQL admin role did not become available within {SECONDS}s after bootstrap.": (
        "Административная роль PostgreSQL не стала доступна за {SECONDS} с после bootstrap."
    ),
    "ODPM scenario changed: {PREVIOUS} -> {CURRENT}.\n"
    "Choose: (a) abort  (c) continue\n": (
        "Сценарий ODPM изменился: {PREVIOUS} -> {CURRENT}.\n"
        "Выберите: (a) отмена  (c) продолжить\n"
    ),
    "ODPM scenario changed: {PREVIOUS} -> {CURRENT}.": (
        "Сценарий ODPM изменился: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL compose service changed: {PREVIOUS} -> {CURRENT}.": (
        "Имя сервиса PostgreSQL в compose изменилось: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL application role {CURRENT} is missing in the running cluster.": (
        "Роль приложения PostgreSQL {CURRENT} отсутствует в работающем кластере."
    ),
    "PostgreSQL application role {ROLE} is missing in the running cluster.\n"
    "Choose: (a) abort  (b) create role now\n": (
        "Роль приложения PostgreSQL {ROLE} отсутствует в работающем кластере.\n"
        "Выберите: (a) отмена  (b) создать роль сейчас\n"
    ),
    "PostgreSQL application role {ROLE} is ready.": (
        "Роль приложения PostgreSQL {ROLE} готова."
    ),
    "PostgreSQL authentication failed for role {USER}": (
        "Ошибка аутентификации PostgreSQL для роли {USER}"
    ),
    "PostgreSQL connection failed: {DETAIL}": (
        "Не удалось подключиться к PostgreSQL: {DETAIL}"
    ),
    "PostgreSQL container running: {VALUE}": (
        "Контейнер PostgreSQL запущен: {VALUE}"
    ),
    "PostgreSQL container {SERVICE} is not running; start it before ensuring the role.": (
        "Контейнер PostgreSQL {SERVICE} не запущен; запустите его перед созданием роли."
    ),
    "PostgreSQL credentials check failed after {ATTEMPTS} attempts": (
        "Проверка учётных данных PostgreSQL не удалась после {ATTEMPTS} попыток"
    ),
    "PostgreSQL credentials check timed out after {SECONDS}s for database {DBNAME}": (
        "Истекло время проверки учётных данных PostgreSQL ({SECONDS} с) для базы {DBNAME}"
    ),
    "PostgreSQL database {DBNAME} does not exist yet; "
    "credentials are valid against the cluster and the database may be created later.": (
        "База PostgreSQL {DBNAME} ещё не существует; "
        "учётные данные к кластеру верны, база может быть создана позже."
    ),
    "PostgreSQL in {SERVICE} is not ready yet; wait for startup before ensuring the role.": (
        "PostgreSQL в {SERVICE} ещё не готов; дождитесь запуска перед созданием роли."
    ),
    "PostgreSQL data directory changed: {PREVIOUS} -> {CURRENT}.": (
        "Каталог данных PostgreSQL изменился: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL data directory initialization state changed: {PREVIOUS} -> {CURRENT}.": (
        "Состояние инициализации каталога данных PostgreSQL изменилось: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL data directory initialization state changed: {PREVIOUS} -> {CURRENT}.\n"
    "Choose: (a) abort  (c) continue\n": (
        "Состояние инициализации каталога данных PostgreSQL изменилось: {PREVIOUS} -> {CURRENT}.\n"
        "Выберите: (a) отмена  (c) продолжить\n"
    ),
    "PostgreSQL data directory changed:\n"
    "  previous: {PREVIOUS}\n"
    "  current: {CURRENT}\n"
    "Choose: (a) abort  (b) accept new data path  (c) show wipe instructions\n": (
        "Каталог данных PostgreSQL изменился:\n"
        "  было: {PREVIOUS}\n"
        "  стало: {CURRENT}\n"
        "Выберите: (a) отмена  (b) принять новый каталог  (c) инструкция по очистке\n"
    ),
    "PostgreSQL host port changed: {PREVIOUS} -> {CURRENT}.": (
        "Порт PostgreSQL на host изменился: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL image version changed: {PREVIOUS} -> {CURRENT}.": (
        "Версия образа PostgreSQL изменилась: {PREVIOUS} -> {CURRENT}."
    ),
    "PostgreSQL image version changed:\n"
    "  previous: {PREVIOUS}\n"
    "  current: {CURRENT}\n"
    "Choose: (a) abort  (b) accept and continue  (c) show wipe instructions\n": (
        "Версия образа PostgreSQL изменилась:\n"
        "  было: {PREVIOUS}\n"
        "  стало: {CURRENT}\n"
        "Выберите: (a) отмена  (b) принять и продолжить  (c) инструкция по очистке\n"
    ),
    "PostgreSQL is still starting up": (
        "PostgreSQL ещё запускается"
    ),
    "PostgreSQL ready: {VALUE}": (
        "PostgreSQL готов: {VALUE}"
    ),
    "PostgreSQL role {USER} does not exist": (
        "Роль PostgreSQL {USER} не существует"
    ),
    "PostgreSQL service {SERVICE} did not become ready within {SECONDS}s during baseline adoption.": (
        "Сервис PostgreSQL {SERVICE} не стал готов за {SECONDS} с при принятии baseline."
    ),
    "PostgreSQL service {SERVICE} did not become ready within {SECONDS}s after single-user bootstrap.": (
        "Сервис PostgreSQL {SERVICE} не стал готов за {SECONDS} с после single-user bootstrap."
    ),
    "PostgreSQL startup timeout exceeded": (
        "Превышено время ожидания запуска PostgreSQL"
    ),
    "database configuration drift detected: {KINDS}": (
        "Обнаружен дрейф конфигурации БД: {KINDS}"
    ),
    "database configuration matches last_run snapshot": (
        "Конфигурация БД совпадает со снимком last_run"
    ),
    'database subcommand required: use "odpm database status", '
    '"odpm database ensure-role", or "odpm database pull".': (
        'Укажите подкоманду database: "odpm database status", '
        '"odpm database ensure-role" или "odpm database pull".'
    ),
    "database pull did not print an archive name.": (
        "database pull не вывел имя архива."
    ),
    "database pull produced no step result.": (
        "database pull не вернул результат шага."
    ),
    "database pull step was skipped unexpectedly.": (
        "Шаг database pull неожиданно пропущен."
    ),
    "first database run (no last_run snapshot yet)": (
        "Первый запуск БД (снимок last_run ещё не создан)"
    ),
    "odoo.conf db_host ({CURRENT}) does not match postgres service name ({PREVIOUS}).": (
        "В odoo.conf db_host ({CURRENT}) не совпадает с именем сервиса postgres ({PREVIOUS})."
    ),
    "odoo.conf db_host: {HOST}": (
        "odoo.conf db_host: {HOST}"
    ),
    "odoo.conf db_host out of sync with postgres service ({EXPECTED})": (
        "В odoo.conf db_host не синхронизирован с сервисом postgres ({EXPECTED})"
    ),
    "Directory {START_DIR_PATH} is not a valid odpm project directory. "
    "Please run \"cd {PROJECT_PATH}\" to navigate to the correct location.": (
        "Каталог {START_DIR_PATH} не является odpm катлогом, пожалуйста выполните "
        "команду cd {PROJECT_PATH} для перехода в нужный вам каталог"
    ),
    "Environment variable {VAR} is not set (required for manifest field {FIELD})": (
        "Переменная окружения {VAR} не задана (нужна для поля manifest {FIELD})"
    ),
    "Do not change this file, its content is generating automatically": (
        "Не изменяйте данный файл, его содержимое генерируется автоматически"
    ),
    "Do not change this param, it is generating automatically": (
        "Не изменяйте данный параметр, его значение генерируется автоматически"
    ),
    'Do not change, it will get from "db_manager_password" param from config.json file': (
        'Не изменяйте данный параметр, его значение будет взято из параметра '
        '"db_manager_password" файла конфигурации config.json'
    ),
    "docker build failed with exit code {EXIT_CODE}": (
        "docker build завершился с кодом {EXIT_CODE}"
    ),
    "docker push failed with exit code {EXIT_CODE}": (
        "docker push завершился с кодом {EXIT_CODE}"
    ),
    "kaniko build failed with exit code {EXIT_CODE}": (
        "сборка kaniko завершилась с кодом {EXIT_CODE}"
    ),
    "Unknown CI image builder {BUILDER!r}; expected one of: {ALLOWED}": (
        "Неизвестный бэкенд сборки CI-образа {BUILDER!r}; ожидается одно из: {ALLOWED}"
    ),
    "Unknown Kaniko executor mode {MODE!r}; expected one of: {ALLOWED}": (
        "Неизвестный режим Kaniko executor {MODE!r}; ожидается одно из: {ALLOWED}"
    ),
    "Kaniko --image-push in docker-run mode requires {PATH} "
    "(docker login credentials). Create it, or use ODPM_KANIKO_EXECUTOR_MODE=direct "
    "with registry credentials available to the executor.": (
        "Для Kaniko --image-push в режиме docker-run нужен файл {PATH} "
        "(учётные данные docker login). Создайте его или используйте "
        "ODPM_KANIKO_EXECUTOR_MODE=direct с credentials, доступными executor."
    ),
    "Kaniko executor wrapper {PATH} is not a file; check {ENV}.": (
        "Wrapper Kaniko executor {PATH} не является файлом; проверьте {ENV}."
    ),
    "Kaniko executor wrapper {PATH} is not executable; check {ENV}.": (
        "Wrapper Kaniko executor {PATH} не исполняемый; проверьте {ENV}."
    ),
    "{ENV}=1 requires sudo on PATH for Kaniko direct mode.": (
        "{ENV}=1 требует sudo в PATH для режима Kaniko direct."
    ),
    "Kaniko direct mode with {ENV}=1 requires passwordless sudo "
    "(sudo -n true failed). Configure sudoers for the executor "
    "binary or set {WRAPPER_ENV} instead.": (
        "Режим Kaniko direct с {ENV}=1 требует passwordless sudo "
        "(sudo -n true не прошёл). Настройте sudoers для бинаря executor "
        "или задайте {WRAPPER_ENV}."
    ),
    "Kaniko direct mode requires a privileged executor launch while "
    "odpm runs as a non-root user. Set {WRAPPER_ENV} to a script that "
    "runs {BIN_ENV} as root (recommended), or set {SUDO_ENV}=1 with "
    "passwordless sudo for the executor binary. odpm itself must not "
    "run as root.": (
        "Режим Kaniko direct требует привилегированного запуска executor, "
        "пока odpm работает не от root. Задайте {WRAPPER_ENV} — скрипт, "
        "запускающий {BIN_ENV} от root (рекомендуется), или {SUDO_ENV}=1 "
        "с passwordless sudo для бинаря executor. Сам odpm не должен "
        "работать от root."
    ),
    "docker compose up failed with exit code {EXIT_CODE}": (
        "docker compose up завершился с кодом {EXIT_CODE}"
    ),
    "docker-compose.yml is missing at {PATH}": (
        "docker-compose.yml отсутствует по пути {PATH}"
    ),
    "Failed to read nested {CONFIG_FILE_NAME} at {MANIFEST_PATH}: {ERROR}": (
        "Не удалось прочитать вложенный {CONFIG_FILE_NAME} ({MANIFEST_PATH}): {ERROR}"
    ),
    "Ensured PostgreSQL application role {ROLE} during baseline adoption.": (
        "Роль приложения PostgreSQL {ROLE} создана при принятии baseline."
    ),
    "Failed to start PostgreSQL service {SERVICE} for baseline adoption.": (
        "Не удалось запустить сервис PostgreSQL {SERVICE} для принятия baseline."
    ),
    "Failed to bootstrap PostgreSQL application role {ROLE} in single-user mode.": (
        "Не удалось создать роль приложения PostgreSQL {ROLE} в single-user режиме."
    ),
    "Failed to ensure PostgreSQL role {ROLE}.": (
        "Не удалось создать или обновить роль PostgreSQL {ROLE}."
    ),
    "Failed to ensure PostgreSQL extensions on template1.": (
        "Не удалось обеспечить расширения PostgreSQL на template1."
    ),
    "File {SOURCE_FILE} with deprecated content was renamed to {DEPRECATED_FILE_NAME}": (
        "Файл {SOURCE_FILE} с устаревшим содержимым был переименован в "
        "{DEPRECATED_FILE_NAME}"
    ),
    "Git dependency {DEPENDENCY_URL} is not available locally; "
    "transitive entries from oca_dependencies.txt and nested odpm.json will be skipped": (
        "Git-зависимость {DEPENDENCY_URL} недоступна локально; "
        "транзитивные записи из oca_dependencies.txt и вложенного odpm.json "
        "будут пропущены"
    ),
    "Git lock source: .odpm/deps.lock.json; run --update-lock after "
    "changing dependencies.": (
        "Источник git lock: .odpm/deps.lock.json; после смены зависимостей "
        "выполните --update-lock."
    ),
    "Git lock source: manifest locks.git in odpm.json (canonical); "
    "edit SHA in locks.git and run --update-lock to sync "
    ".odpm/deps.lock.json.": (
        "Источник git lock: locks.git в odpm.json (канон); правьте SHA в locks.git "
        "и выполните --update-lock для синхронизации .odpm/deps.lock.json."
    ),
    "Git repository URL is empty": (
        "URL git-репозитория пуст"
    ),
    "Git repository URL is empty for link {LINK}": (
        "URL git-репозитория пуст для ссылки {LINK}"
    ),
    "Git repository URL for {FIELD} is empty": (
        "URL git-репозитория для {FIELD} пуст"
    ),
    "Generated compose document must include services": (
        "Сгенерированный compose-документ должен содержать services"
    ),
    "Generated compose document root must be a mapping": (
        "Корень сгенерированного compose-документа должен быть mapping"
    ),
    "Generated compose networks must be a mapping when present": (
        "Секция networks сгенерированного compose должна быть mapping, если присутствует"
    ),
    "Generated compose volumes must be a mapping when present": (
        "Секция volumes сгенерированного compose должна быть mapping, если присутствует"
    ),
    "Host port: {PORT}": (
        "Порт на host: {PORT}"
    ),
    "Interactive input is not available in non-interactive mode.": (
        "Интерактивный ввод недоступен в неинтерактивном режиме."
    ),
    "In the {SCENARIO} scenario use odpm prepare, odpm build, or odpm image "
    "(odpm up / bare compose up is not allowed).": (
        "В сценарии {SCENARIO} используйте odpm prepare, odpm build или odpm image "
        "(odpm up / обычный compose up запрещён)."
    ),
    "crane is required to check remote image presence for layered "
    "CI ensure (install crane or build without registry push).": (
        "для проверки наличия слоистого CI-образа в registry нужен crane "
        "(установите crane или собирайте без push в registry)."
    ),
    "developing project must be a git repository for image app "
    "ensure (git rev-parse HEAD)": (
        "для image app ensure developing-проект должен быть git-репозиторием "
        "(git rev-parse HEAD)"
    ),
    "failed to run crane digest: {ERR}": (
        "не удалось выполнить crane digest: {ERR}"
    ),
    "git rev-parse HEAD failed in {PATH}: {ERR}": (
        "git rev-parse HEAD не удался в {PATH}: {ERR}"
    ),
    "lint ensure requires a digest for base image {REF}": (
        "для lint ensure нужен digest базового образа {REF}"
    ),
    "platform ensure requires a digest for base image {REF} "
    "(crane digest or docker inspect)": (
        "для platform ensure нужен digest базового образа {REF} "
        "(crane digest или docker inspect)"
    ),
    "image lint ensure requires .pre-commit-config.yaml in the "
    "project root after sources prepare": (
        "image lint ensure требует .pre-commit-config.yaml в корне проекта "
        "после prepare --stop-after sources"
    ),
    "layered dockerfile_lint missing USER ${CONTAINER_USER} before bake": (
        "в dockerfile_lint нет USER ${CONTAINER_USER} перед bake"
    ),
    "missing bake_pre_commit module at {PATH} "
    "(odpm install incomplete)": (
        "нет модуля bake_pre_commit по пути {PATH} "
        "(установка odpm неполная)"
    ),
    "missing layered image template {NAME}": (
        "отсутствует шаблон слоистого образа {NAME}"
    ),
    "platform context missing odoo/ or dev_project/ under {PATH}": (
        "в контексте platform нет odoo/ или dev_project/ в {PATH}"
    ),
    "unknown image layer {LAYER}": (
        "неизвестный слой образа {LAYER}"
    ),
    "crane copy failed ({SRC} → {DST}): {ERR}": (
        "crane copy не удался ({SRC} → {DST}): {ERR}"
    ),
    "crane is required to retag remote layered CI images ({SRC} → {DST})": (
        "для переименования remote слоистых CI-образов нужен crane ({SRC} → {DST})"
    ),
    "crane is required to publish layered CI image alias "
    "({SRC} → {DST}) when the cache image is not available "
    "locally (typical after kaniko builds)": (
        "для публикации alias слоистого CI-образа ({SRC} → {DST}) нужен crane, "
        "если cache-образ недоступен локально (типично после сборки kaniko)"
    ),
    "docker is required to retag local layered CI images": (
        "для переименования локальных слоистых CI-образов нужен docker"
    ),
    "docker tag failed ({SRC} → {DST}): {ERR}": (
        "docker tag не удался ({SRC} → {DST}): {ERR}"
    ),
    "docker is required to push layered CI image {REF}": (
        "для push слоистого CI-образа {REF} нужен docker"
    ),
    "docker push failed for {REF}: {ERR}": (
        "docker push не удался для {REF}: {ERR}"
    ),
    "image deps ensure: dependencies are declared in the lock but "
    "no dependency trees remain after excluding developing; "
    "run prepare --stop-after sources first": (
        "image deps ensure: в lock есть dependencies, но после исключения "
        "developing не осталось деревьев; сначала выполните "
        "prepare --stop-after sources"
    ),
    "layered Dockerfile missing expected FROM stub "
    "ARG {ARG} / FROM ${{{ARG}}}": (
        "в слоистом Dockerfile нет ожидаемого FROM-шаблона "
        "ARG {ARG} / FROM ${{{ARG}}}"
    ),
    "Invalid choice. Please enter one of: {CHOICES}": (
        "Неверный выбор. Введите один из вариантов: {CHOICES}"
    ),
    "Invalid manifest hook {PHASE}: empty command": (
        "Недопустимый manifest hook {PHASE}: пустая команда"
    ),
    "Invalid manifest hook {PHASE}: empty plugin id": (
        "Недопустимый manifest hook {PHASE}: пустой id плагина"
    ),
    "Invalid manifest hook {PHASE}: expected command argv or plugin id": (
        "Недопустимый manifest hook {PHASE}: ожидается argv команды или id плагина"
    ),
    "manifest services.{NAME} is reserved; use service_patches.{NAME} to patch built-in services": (
        "manifest services.{NAME} зарезервировано; для patch встроенных сервисов используйте service_patches.{NAME}"
    ),
    "manifest services.{NAME}.source must be a non-empty name.": (
        "manifest services.{NAME}.source должно быть непустым именем."
    ),
    "manifest services.{NAME}.source references unknown service_sources entry {SOURCE!r}": (
        "manifest services.{NAME}.source ссылается на неизвестный service_sources {SOURCE!r}"
    ),
    "manifest services.{SVC}.networks references logical network {NET!r}; "
    "set {ENV}={NET} in .env or remove explicit networks": (
        "manifest services.{SVC}.networks ссылается на логическую сеть {NET!r}; "
        "задайте {ENV}={NET} в .env или уберите явные networks"
    ),
    'manifest v1 does not support scenarios; run "odpm manifest migrate --write" to upgrade to manifest v2.': (
        'manifest v1 не поддерживает scenarios; выполните '
        '"odpm manifest migrate --write" для перехода на manifest v2.'
    ),
    "manifest odoo_conf.options.{KEY} cannot be overridden in scenario \"{SCENARIO}\".\n\nKeys managed by odpm in this scenario:\n  {KEYS}\n\ndb_* overrides are allowed only in scenario \"ci\".": (
        "manifest odoo_conf.options.{KEY} нельзя переопределять в сценарии \"{SCENARIO}\".\n\n"
        "Ключи, которыми управляет odpm в этом сценарии:\n"
        "  {KEYS}\n\n"
        "Переопределения db_* разрешены только в сценарии \"ci\"."
    ),
    "manifest odoo_conf.options.{KEY} is reserved; odpm manages this option automatically": (
        "manifest odoo_conf.options.{KEY} зарезервировано; odpm управляет этой опцией автоматически"
    ),
    "{SOURCE} cannot declare reserved compose service {NAME}; use manifest service_patches instead": (
        "{SOURCE} не может объявлять зарезервированный compose-сервис {NAME}; используйте service_patches в manifest"
    ),
    "Invalid {ENV}={VALUE!r} (use lowercase letters, digits, '-'; must start with a letter); prefix disabled": (
        "Недопустимое значение {ENV}={VALUE!r} (строчные буквы, цифры, '-'; "
        "должно начинаться с буквы); префикс отключён"
    ),
    "Invalid {ENV}={VALUE!r} (use lowercase letters, digits, '-'; must start with a letter); suffix disabled": (
        "Недопустимое значение {ENV}={VALUE!r} (строчные буквы, цифры, '-'; "
        "должно начинаться с буквы); суффикс отключён"
    ),
    "{AFFIX_ENV} is set; ignoring {LEGACY_ENV}={VALUE!r} (postgres service will be {DB_NAME})": (
        "Задан {AFFIX_ENV}; {LEGACY_ENV}={VALUE!r} игнорируется "
        "(сервис postgres будет {DB_NAME})"
    ),
    "Invalid {ENV}={VALUE!r}; using 0": (
        "Недопустимое значение {ENV}={VALUE!r}; используется 0"
    ),
    "Invalid host port {PORT!r} ({CONTEXT})": (
        "Недопустимый host-порт {PORT!r} ({CONTEXT})"
    ),
    "Host port {PORT} out of range 1..65535 ({CONTEXT})": (
        "Host-порт {PORT} вне диапазона 1..65535 ({CONTEXT})"
    ),
    "Leaving IPv6 compose port unchanged: %r": (
        "IPv6 compose-порт оставлен без изменений: %r"
    ),
    "Leaving bare container-only compose port unchanged: %r": (
        "Compose-порт только контейнера оставлен без изменений: %r"
    ),
    "Leaving unparseable compose port dict unchanged: %r": (
        "Неразборчивый dict compose-порта оставлен без изменений: %r"
    ),
    "Leaving unparseable compose port unchanged: %r": (
        "Неразборчивый compose-порт оставлен без изменений: %r"
    ),
    "Invalid {ENV}=%r (use lowercase letters, digits, '_' or '-'); using {DEFAULT}": (
        "Недопустимое значение {ENV}=%r (строчные буквы, цифры, '_' или '-'); "
        "используется {DEFAULT}"
    ),
    "Invalid {ENV}={VALUE!r} (use lowercase letters, digits, '-'; must start with a letter); compose network disabled": (
        "Недопустимое значение {ENV}={VALUE!r} (строчные буквы, цифры, '-'; "
        "должно начинаться с буквы); compose network отключена"
    ),
    "Invalid %s=%r, falling back to system locale": (
        "Недопустимое значение %s=%r, используется системная локаль"
    ),
    "Invalid %s=%r, using system locale %s": (
        "Недопустимое значение %s=%r, используется системная локаль %s"
    ),
    "Invalid debugger backend choice %r, using %s": (
        "Недопустимое значение backend отладчика %r, используется %s"
    ),
    "Invalid local plugin module name: {NAME!r}": (
        "Недопустимое имя локального модуля плагина: {NAME!r}"
    ),
    "Invalid ODPM_IDE choice %r, using %s": (
        "Недопустимое значение ODPM_IDE %r, используется %s"
    ),
    "Invalid {LABEL} odpm.json at {PATH}: {DETAIL}": (
        "Недопустимый {LABEL} odpm.json в {PATH}: {DETAIL}"
    ),
    "Invalid manifest_schema value {VALUE!r}; expected an integer.": (
        "Недопустимое значение manifest_schema {VALUE!r}; ожидается целое число."
    ),
    "Invalid {FIELD} value {VALUE!r}; expected a semantic version "
    "(for example 4.4 or 4.4.0).": (
        "Недопустимое значение {FIELD} {VALUE!r}; ожидается семантическая версия "
        "(например 4.4 или 4.4.0)."
    ),
    "If you want drop this file to default values, just delete it": (
        "Если вы хотите сбросить настройки этого файла в параметры по умолчанию, "
        "просто удалите его."
    ),
    "Hook plugin {PLUGIN_ID} does not implement {METHOD}": (
        "Плагин хука {PLUGIN_ID} не реализует {METHOD}"
    ),
    "Nested {CONFIG_FILE_NAME} at {MANIFEST_PATH} must be a JSON object": (
        "Вложенный {CONFIG_FILE_NAME} ({MANIFEST_PATH}) должен быть JSON-объектом"
    ),
    "Nested odpm.json at {MANIFEST_PATH} declares odoo_version {NESTED_VERSION}, "
    "host project uses {HOST_VERSION}": (
        "Вложенный odpm.json ({MANIFEST_PATH}) задаёт odoo_version {NESTED_VERSION}, "
        "в host-проекте используется {HOST_VERSION}"
    ),
    "Nested odpm.json at {MANIFEST_PATH} declares python_version {NESTED_VERSION}, "
    "host project uses {HOST_VERSION}": (
        "Вложенный odpm.json ({MANIFEST_PATH}) задаёт python_version {NESTED_VERSION}, "
        "в host-проекте используется {HOST_VERSION}"
    ),
    "Manifest at {PATH} is not valid JSON.": (
        "Файл manifest {PATH} не является корректным JSON."
    ),
    "Manifest at {PATH} is valid ({SCHEMA} JSON Schema).": (
        "Манифест {PATH} корректен (JSON Schema {SCHEMA})."
    ),
    "Manifest file not found at {PATH}.": (
        "Файл манифеста не найден: {PATH}."
    ),
    "Manifest hook {PHASE} failed: {COMMAND}": (
        "Manifest hook {PHASE} завершился с ошибкой: {COMMAND}"
    ),
    "Manifest is already manifest_schema 2.": (
        "Манифест уже использует manifest_schema 2."
    ),
    "Manifest root must be a JSON object.": (
        "Корень манифеста должен быть JSON-объектом."
    ),
    "Manifest requires odpm manager {REQUIRES} or newer; "
    "current manager is {ODPM_VERSION}.": (
        "Manifest требует odpm менеджер {REQUIRES} или новее; "
        "текущий менеджер {ODPM_VERSION}."
    ),
    'manifest subcommand required: use "odpm manifest migrate" or '
    '"odpm manifest validate".': (
        'Укажите подкоманду manifest: "odpm manifest migrate" или '
        '"odpm manifest validate".'
    ),
    "manifest locks.git vs deps.lock.json differ: {DETAIL}": (
        "locks.git в manifest и deps.lock.json расходятся: {DETAIL}"
    ),
    ".odpm/secrets.json has placeholder values for keys: {KEYS}": (
        "В .odpm/secrets.json для ключей указаны заглушки: {KEYS}"
    ),
    ".odpm/secrets.json is missing required keys: {KEYS}": (
        "В .odpm/secrets.json отсутствуют обязательные ключи: {KEYS}"
    ),
    "Scenario {SCENARIO} requires .odpm/secrets.json with keys: {KEYS}; "
    "copy from .odpm/secrets.example.json or pass --secrets-file": (
        "Для сценария {SCENARIO} нужен .odpm/secrets.json с ключами: {KEYS}; "
        "скопируйте из .odpm/secrets.example.json или передайте --secrets-file"
    ),
    "Scenario {SCENARIO} requires .odpm/secrets.json; "
    "copy from .odpm/secrets.example.json or pass --secrets-file": (
        "Для сценария {SCENARIO} нужен .odpm/secrets.json; "
        "скопируйте из .odpm/secrets.example.json или передайте --secrets-file"
    ),
    "service_sources key {NAME!r} is invalid; "
    "use lowercase letters, digits, and underscores "
    "(must start with a letter).": (
        "Ключ service_sources {NAME!r} недопустим; "
        "используйте строчные буквы, цифры и подчёркивания "
        "(имя должно начинаться с буквы)."
    ),
    "service_sources.{NAME} must be a non-empty git link.": (
        "service_sources.{NAME} должно быть непустой git-ссылкой."
    ),
    "Service source {NAME} is not materialized (required for manifest field {FIELD})": (
        "Источник service_sources {NAME} ещё не materialized "
        "(нужен для поля manifest {FIELD})"
    ),
    "Compose service reference {NAME} cannot be resolved (required for manifest field {FIELD})": (
        "Ссылка на compose-сервис {NAME} не может быть раскрыта "
        "(нужна для поля manifest {FIELD})"
    ),
    "Configuration references secrets (@secret) but .odpm/secrets.json is missing; create it or pass --secrets-file (required for field {FIELD})": (
        "В конфигурации есть ссылки на секреты (@secret), но нет .odpm/secrets.json; "
        "создайте файл или передайте --secrets-file (нужно для поля {FIELD})"
    ),
    "Configuration references secrets (@secret) but .odpm/secrets.json is missing; create it or pass --secrets-file (required keys: {KEYS})": (
        "В конфигурации есть ссылки на секреты (@secret), но нет .odpm/secrets.json; "
        "создайте файл или передайте --secrets-file (нужные ключи: {KEYS})"
    ),
    "Secret {KEY} is not set in .odpm/secrets.json (required for field {FIELD})": (
        "Секрет {KEY} не задан в .odpm/secrets.json "
        "(нужен для поля {FIELD})"
    ),
    "Secret {KEY} still has a placeholder value (required for field {FIELD})": (
        "Секрет {KEY} всё ещё содержит значение-заглушку "
        "(нужен для поля {FIELD})"
    ),
    "Security profile hardened: {FIELD} is missing or empty in user_settings.json; prefer ${{@secret:...}} (file not modified)": (
        "Профиль безопасности hardened: поле {FIELD} отсутствует или пусто в "
        "user_settings.json; предпочтительна ссылка ${{@secret:...}} (файл не изменён)"
    ),
    "Security profile hardened: {FIELD} in user_settings.json is not a ${{@secret:...}} reference (file not modified)": (
        "Профиль безопасности hardened: поле {FIELD} в user_settings.json не является "
        "ссылкой ${{@secret:...}} (файл не изменён)"
    ),
    "Service source {NAME} file:// path does not exist: {PATH}": (
        "Путь file:// источника service_sources {NAME} не существует: {PATH}"
    ),
    "Service source {NAME} materialize failed: {PATH}": (
        "Не удалось materialize источник service_sources {NAME}: {PATH}"
    ),
    "Materialized service source {NAME} at {PATH}": (
        "Materialized источник service_sources {NAME} в {PATH}"
    ),
    "--no-git-update requires existing service_sources directories: {PATHS}": (
        "--no-git-update требует существующие каталоги service_sources: {PATHS}"
    ),
    "service_sources file:// link must be a non-empty path.": (
        "Ссылка service_sources file:// должна быть непустым путём."
    ),
    "manifest_schema 2 requires requires_odpm (minimum odpm manager version).": (
        "manifest_schema 2 требует поле requires_odpm (минимальная версия менеджера odpm)."
    ),
    "Non-interactive mode requires an existing .env file in the project directory "
    "or under ~/.odpm/.env. Create it manually or set environment variables "
    "(BACKUP_DIR, ODOO_PROJECTS_DIR, PATH_TO_SSH_KEY, ODOO_PORT, POSTGRES_PORT, "
    "DEBUGGER_PORT, GEVENT_PORT, ODPM_SCENARIO, ODPM_LOCALE, ODPM_DEBUGGER_BACKEND, "
    "ODPM_IDE, ODPM_CI_IMAGE_BUILDER, ODPM_CI_IMAGE_PUSH, "
    "ODPM_KANIKO_EXECUTOR_MODE, ODPM_BASE_IMAGE_REGISTRY, "
    "ODPM_BASE_IMAGE_PROFILE) before the "
    "first run.": (
        "В неинтерактивном режиме нужен готовый файл .env в каталоге проекта "
        "или ~/.odpm/.env. Создайте его вручную или задайте переменные окружения "
        "(BACKUP_DIR, ODOO_PROJECTS_DIR, PATH_TO_SSH_KEY, ODOO_PORT, POSTGRES_PORT, "
        "DEBUGGER_PORT, GEVENT_PORT, ODPM_SCENARIO, ODPM_LOCALE, ODPM_DEBUGGER_BACKEND, "
        "ODPM_IDE, ODPM_CI_IMAGE_BUILDER, ODPM_CI_IMAGE_PUSH, "
        "ODPM_KANIKO_EXECUTOR_MODE, ODPM_BASE_IMAGE_REGISTRY, "
        "ODPM_BASE_IMAGE_PROFILE) перед первым запуском."
    ),
    "Invalid {ENV}={VALUE!r} (use {ALLOWED}); using scenario default profile": (
        "Недопустимое {ENV}={VALUE!r} (допустимо: {ALLOWED}); "
        "используется профиль по умолчанию для сценария"
    ),
    "Base image registry is required when using the kaniko builder.": (
        "Префикс registry для base image обязателен при использовании бэкенда kaniko."
    ),
    "Invalid CI image builder choice %r, using %s": (
        "Неверный выбор CI image builder %r, используется %s"
    ),
    "Invalid Kaniko executor mode choice %r, using %s": (
        "Неверный выбор режима Kaniko executor %r, используется %s"
    ),
        "Kaniko base image build requires {ENV} "
    "(registry prefix for a pullable base image).": (
        "Сборка base image через Kaniko требует {ENV} "
        "(префикс registry для pullable base image)."
    ),
    "Kaniko docker-run mode requires a Docker daemon on the build host.": (
        "Режим Kaniko docker-run требует Docker daemon на машине сборки."
    ),
    "Push the final CI image after build? Answer y/yes or n/no (Enter for no):\n": (
        "Пушить финальный CI-образ после сборки? Ответьте y/yes или n/no "
        "(Enter — нет):\n"
    ),
    "Select CI image build backend "
    "(Enter for default {DEFAULT_BUILDER}):\n{OPTIONS}\n": (
        "Выберите бэкенд сборки CI-образа "
        "(Enter — по умолчанию {DEFAULT_BUILDER}):\n{OPTIONS}\n"
    ),
    "Select Kaniko executor mode (Enter for default {DEFAULT_MODE}). "
    "Note: docker-run still requires a Docker daemon:\n{OPTIONS}\n": (
        "Выберите режим Kaniko executor (Enter — по умолчанию {DEFAULT_MODE}). "
        "Внимание: docker-run всё ещё требует Docker daemon:\n{OPTIONS}\n"
    ),
    "Set base image registry prefix for Kaniko "
    "(required, e.g. registry.example.com/odpm):\n": (
        "Укажите префикс registry для base image Kaniko "
        "(обязательно, напр. registry.example.com/odpm):\n"
    ),
    "You selected CI image builder: {SELECTED_BUILDER}\n": (
        "Вы выбрали CI image builder: {SELECTED_BUILDER}\n"
    ),
    "You selected CI image push: {SELECTED_PUSH}\n": (
        "Вы выбрали push CI-образа: {SELECTED_PUSH}\n"
    ),
    "You selected Kaniko executor mode: {SELECTED_MODE}\n": (
        "Вы выбрали режим Kaniko executor: {SELECTED_MODE}\n"
    ),
    "You selected base image registry: {SELECTED_REGISTRY}\n": (
        "Вы выбрали registry для base image: {SELECTED_REGISTRY}\n"
    ),
    "Non-interactive mode requires odoo_version in the developing project's "
    "odpm.json or pass --odoo-version on the command line.": (
        "В неинтерактивном режиме требуется odoo_version в odpm.json "
        "разрабатываемого проекта или параметр --odoo-version в командной строке."
    ),
    "Platform git repository at {odoo_src_dir} is not ready yet; "
    "cloning will run during prepare (git.materialize_platform step).": (
        "Git-репозиторий platform в {odoo_src_dir} ещё не готов; "
        "клонирование выполнится на этапе prepare (шаг git.materialize_platform)."
    ),
    "Please select scenario by number of odpm usage from this list {LIST_OF_SCENARIOS}\n "
    "Press 'Enter' to leave default value:\n": (
        "Пожалуйта выберите ценарий использования odpm из указанного списка "
        "{LIST_OF_SCENARIOS}\n Нажпите 'Enter' чтобы оставить значение по уполчнию:\n"
    ),
    "Please, enter odoo versions of this project. There is list of supported versions: "
    "{AVAILABEL_ODOO_VERSIONS_ARE}. You can leave default {ODOO_LATEST_VERSION} or "
    "write your own. Press 'Enter' to leave default value:\n": (
        "Пожалуйста, выберите версию Odoo для текущего проекта. "
        "Вот список поддерживаемых версий: {AVAILABEL_ODOO_VERSIONS_ARE}. "
        "Вы можете оставить значение по умолчанию {ODOO_LATEST_VERSION} или написать "
        "свою версию из списка. Нажмите 'Enter' чтобы оставить значение по умолчанию:\n"
    ),
    "Pre-commit file {PRE_COMMIT_FILE} was not found at {ODOO_PROJECT_DIR_PATH}": (
        "Pre-commit файл {PRE_COMMIT_FILE} не был найден в каталоге "
        "{ODOO_PROJECT_DIR_PATH}"
    ),
    "Planned changes:": (
        "Планируемые изменения:"
    ),
    "Runtime engine method {METHOD!r} is not implemented for Compose": (
        "Метод движка запуска {METHOD!r} не реализован для Compose"
    ),
    "Running with sudo/root privileges is not permitted.": (
        "Запуск скрипта от root/sudo запрещен"
    ),
    "running command: → git {GIT_ARGS} for {PROJECT}": (
        "Выполняется команда: → git {GIT_ARGS} для {PROJECT}"
    ),
    "Skipping developing lock apply in developer scenario; "
    "git state is managed by the developer": (
        "Пропуск применения lock developing в developer-сценарии; "
        "состояние git управляется разработчиком"
    ),
    "Set debugger port which it will listen. You can leave default "
    "{DEFAULT_DEBUGGER_PORT} or write your own. Press 'Enter' to leave default value:\n": (
        "Укажите порт, который будет слушать сервер Отладчик. Можете оставить "
        "значение по умолчанию {DEFAULT_DEBUGGER_PORT} или укажите свой собственный. "
        "Нажмите 'Enter' чтобы оставить значение по умолчанию:\n"
    ),
    "psycopg2 is required.": (
        "Требуется psycopg2."
    ),
    "Recorded database baseline snapshot at {PATH}.": (
        "Записан снимок baseline БД: {PATH}."
    ),
    "Starting PostgreSQL service {SERVICE} for baseline adoption.": (
        "Запуск сервиса PostgreSQL {SERVICE} для принятия baseline."
    ),
    "Set directory for odoo creating/restoring backups, You can leave default "
    "{DEFAULT_ODOO_BACKUP_DIR} or write your own. Press 'Enter' to leave default "
    "value:": (
        "Укажите каталог создания/восстановления бэкапов odoo, Вы можете оставить "
        "значение по умолчанию {DEFAULT_ODOO_BACKUP_DIR} или написать ваше собственное. "
        "Нажмите 'Enter' чтобы оставить значение по умолчанию:"
    ),
    "Set IDE host name for pydevd_connect (container connects to Debug Server). "
    "Press 'Enter' for default {DEFAULT_HOST}:\n": (
        "Укажите имя хоста IDE для pydevd_connect (контейнер подключается к Debug Server). "
        "Нажмите 'Enter' для значения по умолчанию {DEFAULT_HOST}:\n"
    ),
    "Set gevent port which it will listen. You can leave default {DEFAULT_GEVENT_PORT} "
    "or write your own. Press 'Enter' to leave default value:\n": (
        "Укажите порт, который будет слушать сервер Gevent Websocket. Можете оставить "
        "значение по умолчанию {DEFAULT_GEVENT_PORT} или укажите свой собственный. "
        "Нажмите 'Enter' чтобы оставить значение по умолчанию:\n"
    ),
    "Suspend Odoo until PyCharm Debug Server connects? "
    "Answer y/yes or n/no (Enter for no):\n": (
        "Приостанавливать Odoo до подключения PyCharm Debug Server? "
        "Ответьте y/yes или n/no (Enter — нет):\n"
    ),
    "Set odoo port which it will listen. You can leave default {DEFAULT_ODOO_PORT} or "
    "write your own. Press 'Enter' to leave default value:\n": (
        "Укажите порт, который будет слушать odoo. Можете оставить значение по умолчанию"
        " {DEFAULT_ODOO_PORT} или укажите свой собственный. "
        "Нажмите 'Enter' чтобы оставить значение по умолчанию:\n"
    ),
    "Set odpm host message language. System locale is {SYSTEM_LOCALE}. "
    "Press 'Enter' to keep the system default or type a locale "
    "(for example ru_RU):": (
        "Укажите язык сообщений odpm на host. Локаль системы: {SYSTEM_LOCALE}. "
        "Нажмите 'Enter', чтобы оставить системную локаль, или введите локаль "
        "(например ru_RU):"
    ),
    "Set other odoo projects sources directory, You can leave default "
    "{DEFAULT_ODOO_PROJECTS_SRC_DIR} or write your own. Press 'Enter' to leave "
    "default value:": (
        "Укажите каталог хранения исходных текстов других проектов odoo, Вы можете "
        "оставить значение по умолчанию {DEFAULT_ODOO_PROJECTS_SRC_DIR} или написать "
        "ваше собственное. Нажмите 'Enter' чтобы оставить значение по умолчанию:"
    ),
    "Set PostgreSQL database server port which it will listen. You can leave default "
    "{DEFAULT_POSTGRES_PORT} or write your own. Press 'Enter' to leave default value:\n": (
        "Укажите порт, который будет слушать сервер PostgreSQL. Можете оставить "
        "значение по умолчанию {DEFAULT_POSTGRES_PORT} или укажите свой собственный. "
        "Нажмите 'Enter' чтобы оставить значение по умолчанию:\n"
    ),
    "Switching project {PROJECT_NAME} to branch {BRANCH_NAME}": (
        "Переключение проекта {PROJECT_NAME} на ветку {BRANCH_NAME}"
    ),
    "The {ODOO_GIT_LINK_PARAM} parameter can only be used together with the "
    "{INIT_PARAM} parameter": (
        "Параметр {ODOO_GIT_LINK_PARAM} может использоваться только совместно с "
        "параметром {INIT_PARAM}"
    ),
    "This dir is already {PROJECT_NAME} project": (
        "Данный каталог уже является {PROJECT_NAME} проектом"
    ),
    "To change PostgreSQL major version:\n"
    "1. Stop containers (docker compose down).\n"
    "2. Back up Odoo databases if needed.\n"
    "3. Remove the PostgreSQL data directory: {DATA_PATH}\n"
    "4. Run: odpm --accept-database-drift=postgres_major\n"
    "Alternatively delete {LAST_RUN_REL} and run odpm again.": (
        "Чтобы сменить major-версию PostgreSQL:\n"
        "1. Остановите контейнеры (docker compose down).\n"
        "2. При необходимости сделайте резервную копию баз Odoo.\n"
        "3. Удалите каталог данных PostgreSQL: {DATA_PATH}\n"
        "4. Запустите: odpm --accept-database-drift=postgres_major\n"
        "Либо удалите {LAST_RUN_REL} и снова запустите odpm."
    ),
    "To use a different PostgreSQL data directory:\n"
    "1. Stop containers (docker compose down).\n"
    "2. Move or remove the old data under {PREVIOUS}.\n"
    "3. Run: odpm --accept-database-drift=data_path\n"
    "Current configured path: {CURRENT}.": (
        "Чтобы использовать другой каталог данных PostgreSQL:\n"
        "1. Остановите контейнеры (docker compose down).\n"
        "2. Переместите или удалите старые данные в {PREVIOUS}.\n"
        "3. Запустите: odpm --accept-database-drift=data_path\n"
        "Текущий настроенный путь: {CURRENT}."
    ),
    "Updated database baseline snapshot at {PATH}.": (
        "Обновлён снимок baseline базы данных: {PATH}."
    ),
    'This is not {PROJECT_NAME} directory. If you want to init new project use '
    '"{PROJECT_NAME} {INIT_PARAM}" command': (
        "Данный каталог не является odpm проектом. Если вы хотите создать новый "
        "проект, используйте команду '{PROJECT_NAME} {INIT_PARAM}'. "
    ),
    "Unexpected PostgreSQL connection error: {DETAIL}": (
        "Неожиданная ошибка подключения к PostgreSQL: {DETAIL}"
    ),
    "Unsupported odpm extension API version {VERSION}{LABEL}; "
    "supported versions: {SUPPORTED}.": (
        "Неподдерживаемая версия API расширений odpm {VERSION}{LABEL}; "
        "поддерживаемые версии: {SUPPORTED}."
    ),
    "Unsupported base image distro {DISTRO_NAME}/{DISTRO_VERSION}; "
    "only debian is supported ({SUPPORTED}). "
    "Change distro_name/distro_version in odpm.json (or --distro-name/--distro-version).": (
        "Неподдерживаемый дистрибутив базового образа {DISTRO_NAME}/{DISTRO_VERSION}; "
        "поддерживается только debian ({SUPPORTED}). "
        "Измените distro_name/distro_version в odpm.json "
        "(или --distro-name/--distro-version)."
    ),
    "Unsupported manifest_schema {SCHEMA}.": (
        "Неподдерживаемый manifest_schema {SCHEMA}."
    ),
    "Unsupported manifest_schema {SCHEMA}; this manager supports "
    "manifest_schema up to {MAX_SCHEMA}.": (
        "Неподдерживаемый manifest_schema {SCHEMA}; этот менеджер поддерживает "
        "manifest_schema до {MAX_SCHEMA}."
    ),
    "Unknown ODPM_SCENARIO=%r, using %s": (
        "Неизвестный ODPM_SCENARIO=%r, используется %s"
    ),
    "Unknown {ENV}={VALUE!r}, using managed network": (
        "Неизвестное значение {ENV}={VALUE!r}, используется managed network"
    ),
    "Unknown manifest hook plugin id: {PLUGIN_ID}": (
        "Неизвестный id плагина manifest hook: {PLUGIN_ID}"
    ),
    "Unsupported odpm.json contract line {CONTRACT}; supported values are "
    "{SUPPORTED}.": (
        "Неподдерживаемая строка контракта odpm.json {CONTRACT}; допустимые "
        "значения: {SUPPORTED}."
    ),
    "Updated PostgreSQL application role {ROLE}.": (
        "Обновлена роль приложения PostgreSQL {ROLE}."
    ),
    "user_settings.json sidecars cannot include built-in service {NAME}": (
        "user_settings.json sidecars не может включать встроенный сервис {NAME}"
    ),
    "user_settings.json sidecars must be an object of service name to boolean": (
        "user_settings.json sidecars должен быть объектом «имя сервиса → boolean»"
    ),
    "user_settings.json sidecars refers to unknown compose service {NAME}": (
        "user_settings.json sidecars ссылается на неизвестный compose-сервис {NAME}"
    ),
    "user_settings.json sidecars.{NAME} must be a boolean (true or false)": (
        "user_settings.json sidecars.{NAME} должен быть boolean (true или false)"
    ),
    "You do not set where developing project is situated. You can set it with --init "
    "command. Example: '--init file:///home/user/projects/your_directory_for_project' or "
    "directly form git repo --init "
    "https://github.com/aayartsev/odoo_demo_project.git'. You also can set it in "
    "user_settings.json file in key 'developing_project'": (
        "Вы не указали разрабатываемый проект. Вы можете указать это при использовании "
        "--init команды. Например: '--init file:///home/user/projects/"
        "your_directory_for_project' или напрямую из git репозитория --init "
        "https://github.com/aayartsev/odoo_demo_project.git'. Вы так же можете указать "
        "это в файле user_settings.json в ключе 'developing_project'"
    ),
    "You need to add your user {CURRENT_USER} to group {LINUX_DOCKER_GROUPNAME} run "
    "this command as root or sudo:  usermod -a -G {LINUX_DOCKER_GROUPNAME} "
    "{CURRENT_USER} then reboot your computer": (
        "Вам необходимо добавить пользователя {CURRENT_USER} в группу "
        "{LINUX_DOCKER_GROUPNAME}\n запустите следующую команду от имени root или с "
        "помощью sudo:  usermod -a -G {LINUX_DOCKER_GROUPNAME} {CURRENT_USER}\n "
        "Затем перезапустите ваш компьютер"
    ),
    "You selected the system default locale for odpm messages: {SELECTED_LOCALE}\n": (
        "Вы выбрали системную локаль по умолчанию для сообщений odpm: {SELECTED_LOCALE}\n"
    ),
    "You selected this locale for odpm messages: {SELECTED_LOCALE}\n": (
        "Вы выбрали следующую локаль для сообщений odpm: {SELECTED_LOCALE}\n"
    ),
    "You select {SELECTED_ODPM_SCENARIO} scenario  for odpm usage\n": (
        "Вы выбрали ценарий {SELECTED_ODPM_SCENARIO} для использования odpm\n"
    ),
    "You select this odoo backups dir: {SELECTED_ODOO_BACKUPS_DIR}\n": (
        "Вы выбрали следующий каталог для использования бэкапов odoo: "
        "{SELECTED_ODOO_BACKUPS_DIR}\n"
    ),
    "You select this odoo version: {SELECTED_ODOO_VERSION}\n": (
        "Вы выбрали следующую версию odoo: {SELECTED_ODOO_VERSION}\n"
    ),
    "You select this other odoo projects sources dir: {SELECTED_ODOO_PROJECTS_DIR}\n": (
        "Вы выбрали следующий каталог для хранения исходных текстов других odoo "
        "проектов: {SELECTED_ODOO_PROJECTS_DIR}\n"
    ),
    "You select this port for which Odoo Gevent Websocket System will listen: "
    "{SELECTED_GEVENT_PORT}\n": (
        "Вы выбрали следующий порт, который будет слушать Odoo Gevent Websocket System: "
        "{SELECTED_GEVENT_PORT}\n"
    ),
    "You select this port for which odoo will listen: {SELECTED_ODOO_PORT}\n": (
        "Вы выбрали следующий порт, который будет слушать odoo: {SELECTED_ODOO_PORT}\n"
    ),
    "You select this port for which PostgreSQL database server will listen: "
    "{SELECTED_POSTGRES_PORT}\n": (
        "Вы выбрали следующий порт, который будет слушать сервер PostgreSQL: "
        "{SELECTED_POSTGRES_PORT}\n"
    ),
    "Select debugger backend for developer scenario "
    "(Enter for default {DEFAULT_BACKEND}):\n{OPTIONS}\n": (
        "Выберите backend отладчика для сценария developer "
        "(Enter — по умолчанию {DEFAULT_BACKEND}):\n{OPTIONS}\n"
    ),
    "You selected debugger backend: {SELECTED_BACKEND}\n": (
        "Вы выбрали backend отладчика: {SELECTED_BACKEND}\n"
    ),
    "Select IDE configuration to generate "
    "(Enter for default {DEFAULT_IDE}):\n{OPTIONS}\n": (
        "Выберите конфигурацию IDE для генерации "
        "(Enter — по умолчанию {DEFAULT_IDE}):\n{OPTIONS}\n"
    ),
    "You selected IDE configuration: {SELECTED_IDE}\n": (
        "Вы выбрали конфигурацию IDE: {SELECTED_IDE}\n"
    ),
    "You selected debugger connect host: {SELECTED_HOST}\n": (
        "Вы выбрали хост подключения отладчика: {SELECTED_HOST}\n"
    ),
    "You selected debugger suspend on connect: {SELECTED_SUSPEND}\n": (
        "Вы выбрали приостановку при подключении отладчика: {SELECTED_SUSPEND}\n"
    ),
    "You select this port for which Python Debugger will listen: "
    "{SELECTED_DEBUGGER_PORT}\n": (
        "Вы выбрали следующий порт, который будет слушать Python Debugger: "
        "{SELECTED_DEBUGGER_PORT}\n"
    ),
    "Attached to container output. Detailed technical logs below are in English.": (
        "Подключение к выводу контейнера. Подробные технические логи ниже — на английском."
    ),
    "Check `docker compose ps` and the English log output above for details.": (
        "Проверьте `docker compose ps` и английский лог выше для подробностей."
    ),
    "Checking out {REF} for {PROJECT}": (
        "Переключение на {REF} для {PROJECT}"
    ),
    "Compose stack is healthy; reusing existing containers without --force-recreate": (
        "Стек compose в порядке; перезапуск без --force-recreate"
    ),
    "Container start skipped (odpm prepare).": (
        "Запуск контейнеров пропущен (odpm prepare)."
    ),
    "Control+C pressed; stopping.": "Нажато Control+C; остановка.",
    "Git dependency lock updated; container start skipped.": (
        "Git dependency lock обновлён; запуск контейнеров пропущен."
    ),
    "Preparing your Odoo environment (dependencies, templates, compose files)...": (
        "Подготовка окружения Odoo (зависимости, шаблоны, compose)..."
    ),
    "Project files are ready.": "Файлы проекта готовы.",
    "Starting containers with Docker Compose...": (
        "Запуск контейнеров через Docker Compose..."
    ),
    "Warnings:": (
        "Предупреждения:"
    ),
    "Wrote .odpm/deps.lock.json; manifest locks.git unchanged "
    "(use --sync-manifest-locks with --update-lock)": (
        "Записан .odpm/deps.lock.json; manifest locks.git не изменён "
        "(используйте --sync-manifest-locks с --update-lock)"
    ),
    "Wrote git dependency lock to {PATH}": (
        "Записан git lock зависимостей в {PATH}"
    ),
    "Wrote locks.git to {PATH}": (
        "Записан locks.git в {PATH}"
    ),
    "Wrote manifest v2 to {PATH}.": (
        "Записан manifest v2 в {PATH}."
    ),
    "When Odoo is ready, open http://localhost:{ODOO_PORT}": (
        "Когда Odoo будет готов, откройте http://localhost:{ODOO_PORT}"
    ),
    "Infisical HTTP {STATUS} for {PATH}": (
        "Infisical HTTP {STATUS} для {PATH}"
    ),
    "Infisical request failed: {DETAIL}": (
        "Запрос Infisical не удался: {DETAIL}"
    ),
    "Infisical requires exactly one of project_id or project_slug": (
        "Infisical требует ровно одно из полей project_id или project_slug"
    ),
    "Infisical environment_slug is required": (
        "Для Infisical обязателен environment_slug"
    ),
    "Infisical secrets missing after fetch: {KEYS}": (
        "После fetch Infisical отсутствуют секреты: {KEYS}"
    ),
    "Missing Infisical credentials: {KEYS}": (
        "Отсутствуют учётные данные Infisical: {KEYS}"
    ),
    "Unknown secrets provider: {NAME}": (
        "Неизвестный провайдер секретов: {NAME}"
    ),
    "cannot fetch secrets: project directory is not set": (
        "нельзя получить секреты: каталог проекта не задан"
    ),
    # Cluster scenario (ADR-031).
    "Cannot parse conf.d file {PATH}: {DETAIL}": (
        "Не удалось разобрать файл conf.d {PATH}: {DETAIL}"
    ),
    "Cannot read {ENV} file {PATH}: {DETAIL}": (
        "Не удалось прочитать файл из {ENV} ({PATH}): {DETAIL}"
    ),
    "Cluster image build context contains a secret value in {PATH}; the cluster "
    "image must not contain passwords. Remove it from the project sources or pass "
    "it to the pod via environment or a file.": (
        "В контексте сборки образа cluster найдено значение секрета в {PATH}; "
        "в образе cluster не должно быть паролей. Уберите его из исходников "
        "проекта или передайте в под переменной окружения или файлом."
    ),
    "Could not acquire the database init lock for {DBNAME} within {SECONDS}s "
    "(another pod may still be initializing it)": (
        "Не удалось получить блокировку инициализации базы {DBNAME} за {SECONDS} с "
        "(возможно, другой под ещё её инициализирует)"
    ),
    "Database {DBNAME} is being initialized by another pod; waiting": (
        "База {DBNAME} инициализируется другим подом; ожидание"
    ),
    "Initialization of tenant database {DBNAME} did not complete ({REASON}); "
    "see the log above, then recreate the database empty": (
        "Инициализация базы клиента {DBNAME} не завершилась ({REASON}); "
        "смотрите журнал выше, затем пересоздайте базу пустой"
    ),
    "Invalid PostgreSQL port {VALUE!r} (from {SOURCE})": (
        "Неверный порт PostgreSQL {VALUE!r} (источник: {SOURCE})"
    ),
    "PostgreSQL database {DBNAME} does not exist; it must be created before the "
    "pod starts": (
        "База PostgreSQL {DBNAME} не существует; её нужно создать до запуска пода"
    ),
    "Tenant database name is not set: pass -d <name> or PGDATABASE to the pod": (
        "Имя базы клиента не задано: передайте поду -d <имя> или PGDATABASE"
    ),
    "Tenant database {DBNAME} is empty and {ENV} is not set; the administrator "
    "password is required to initialize it": (
        "База клиента {DBNAME} пуста, а {ENV} не задана; для инициализации "
        "нужен пароль администратора"
    ),
    "Tenant database {DBNAME} is partially initialized ({REASON}); restore it or "
    "recreate it empty, then restart the pod": (
        "База клиента {DBNAME} инициализирована частично ({REASON}); восстановите "
        "её из копии или пересоздайте пустой, затем перезапустите под"
    ),
    "Tenant database {DBNAME}: {STATE} ({REASON})": (
        "База клиента {DBNAME}: {STATE} ({REASON})"
    ),
    "cluster: instance mode {INSTANCE_MODE}, run mode {RUN_MODE}, "
    "database {DBNAME}, websocket port {WEBSOCKET_PORT}; PostgreSQL: {PG}; "
    "odoo.conf options: {OPTIONS}": (
        "cluster: режим экземпляра {INSTANCE_MODE}, режим запуска {RUN_MODE}, "
        "база {DBNAME}, порт websocket {WEBSOCKET_PORT}; PostgreSQL: {PG}; "
        "параметры odoo.conf: {OPTIONS}"
    ),
    "Database name from -d ({ARG}) differs from {ENV} ({ENV_VALUE}); using -d": (
        "Имя базы из -d ({ARG}) отличается от {ENV} ({ENV_VALUE}); используется -d"
    ),
    "Instance mode shared needs Odoo {MIN_MAJOR} or newer; the image has Odoo "
    "{VERSION}": (
        "Режиму экземпляра shared нужна Odoo {MIN_MAJOR} или новее; в образе "
        "Odoo {VERSION}"
    ),
    "Instance mode shared serves many databases; remove -d {DBNAME} from the "
    "pod command (or set {ENV}=single)": (
        "Режим экземпляра shared обслуживает много баз; уберите -d {DBNAME} из "
        "команды пода (или задайте {ENV}=single)"
    ),
    "Instance mode shared: the PostgreSQL role is not set; set PGUSER for the pod": (
        "Режим экземпляра shared: роль PostgreSQL не задана; задайте поду PGUSER"
    ),
    "Instance mode shared: {ENV}={DBNAME} is ignored; the database is chosen by "
    "the site address": (
        "Режим экземпляра shared: {ENV}={DBNAME} не используется; база "
        "выбирается по адресу сайта"
    ),
    "PostgreSQL role {USER} has no permission to connect to database postgres; "
    "instance mode shared needs it": (
        "У роли PostgreSQL {USER} нет права входа в базу postgres; оно нужно "
        "режиму экземпляра shared"
    ),
    "PostgreSQL role {USER} has no permission to connect to database {DBNAME}": (
        "У роли PostgreSQL {USER} нет права входа в базу {DBNAME}"
    ),
    "PostgreSQL service database postgres does not exist; instance mode shared "
    "needs it": (
        "Служебной базы PostgreSQL postgres нет; она нужна режиму экземпляра shared"
    ),
    "Run mode bootstrap_only needs the tenant database as -d <name> on the "
    "command; {ENV} is not used for it": (
        "Режиму запуска bootstrap_only нужна база клиента в команде: -d <имя>; "
        "{ENV} для него не используется"
    ),
    "Run mode odoo: {NAMES} ignored; modules are installed and updated only by "
    "run mode bootstrap_only": (
        "Режим запуска odoo: {NAMES} не используются; модули ставит и обновляет "
        "только режим запуска bootstrap_only"
    ),
    "Tenant database {DBNAME}: installed modules {NAMES} in {SECONDS:.1f}s": (
        "База клиента {DBNAME}: установлены модули {NAMES} за {SECONDS:.1f} с"
    ),
    "Tenant database {DBNAME}: modules to install are already installed: {NAMES}": (
        "База клиента {DBNAME}: модули для установки уже установлены: {NAMES}"
    ),
    "Tenant database {DBNAME}: modules to update are not installed, skipped: "
    "{NAMES}": (
        "База клиента {DBNAME}: модули для обновления не установлены, пропущены: "
        "{NAMES}"
    ),
    "Tenant database {DBNAME}: update skipped, every module was installed by "
    "this job": (
        "База клиента {DBNAME}: обновление пропущено, все модули установлены "
        "этой задачей"
    ),
    "Tenant database {DBNAME}: update skipped, no installed modules in the list": (
        "База клиента {DBNAME}: обновление пропущено, в списке нет установленных "
        "модулей"
    ),
    "Tenant database {DBNAME}: updated modules {NAMES} in {SECONDS:.1f}s": (
        "База клиента {DBNAME}: обновлены модули {NAMES} за {SECONDS:.1f} с"
    ),
    "Tenant database {DBNAME}: {STEP} did not complete ({REASON}); some modules "
    "may be installed already, see the log above": (
        "База клиента {DBNAME}: шаг {STEP} не завершился ({REASON}); часть "
        "модулей может быть уже установлена, смотрите журнал выше"
    ),
    "Tenant database {DBNAME}: {STEP} interrupted by a PostgreSQL error "
    "({REASON}); retry the job": (
        "База клиента {DBNAME}: шаг {STEP} прерван ошибкой PostgreSQL "
        "({REASON}); повторите задачу"
    ),
    "Tenant database {DBNAME}: {STEP} stopped, PostgreSQL is out of disk space "
    "({REASON})": (
        "База клиента {DBNAME}: шаг {STEP} остановлен, у PostgreSQL кончилось "
        "место на диске ({REASON})"
    ),
    "{ENV} is ignored in instance mode single": (
        "{ENV} не используется в режиме экземпляра single"
    ),
    "{ENV} is not set; using instance mode {MODE}": (
        "{ENV} не задана; используется режим экземпляра {MODE}"
    ),
    "{ENV} must be one of {VALUES}, got {VALUE!r}": (
        "{ENV} должна быть одним из значений {VALUES}, получено {VALUE!r}"
    ),
    "{ENV}: 'all' cannot be combined with module names": (
        "{ENV}: 'all' нельзя сочетать с именами модулей"
    ),
    "{ENV}: modules not found in the image addons paths: {NAMES}": (
        "{ENV}: модули не найдены в каталогах addons образа: {NAMES}"
    ),
    "{ENV}=all is not supported; list the modules to install, separated by "
    "commas": (
        "{ENV}=all не поддерживается; перечислите модули для установки через "
        "запятую"
    ),
    "cluster: ignoring operations baked into the image at build time: {PARAMS}": (
        "cluster: пропускаются операции, вшитые в образ при сборке: {PARAMS}"
    ),
    "odoo.conf db settings must be empty in cluster scenario": (
        "в сценарии cluster параметры подключения db_* в odoo.conf должны быть пустыми"
    ),
    "{ENV} is not set; using a random Odoo master password for this process": (
        "{ENV} не задана; для этого процесса используется случайный главный "
        "пароль Odoo"
    ),
    "{ENV} must be a positive integer, got {VALUE!r}": (
        "{ENV} должна быть положительным целым числом, получено {VALUE!r}"
    ),
    "{PATH}: option {KEY} is managed by odpm in the cluster scenario and cannot "
    "be set in conf.d": (
        "{PATH}: параметр {KEY} в сценарии cluster задаёт odpm, его нельзя "
        "менять в conf.d"
    ),
}

RU_MESSAGES.update(PLAN_L10N_RU)


def _po_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def write_en_po() -> None:
    """Write en_US catalog (msgstr equals msgid; gettext fallback at runtime)."""
    EN_US_PO.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# English host CLI catalog (msgstr mirrors msgid).",
        'msgid ""',
        'msgstr ""',
        '"Project-Id-Version: odpm\\n"',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
        '"Language: en_US\\n"',
        "",
    ]
    for msgid in sorted(RU_MESSAGES):
        lines.append(f'msgid "{_po_escape(msgid)}"')
        lines.append(f'msgstr "{_po_escape(msgid)}"')
        lines.append("")
    EN_US_PO.write_text("\n".join(lines), encoding="utf-8")


def write_po() -> None:
    RU_PO.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        'msgid ""',
        'msgstr ""',
        '"Project-Id-Version: odpm\\n"',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
        '"Language: ru_RU\\n"',
        "",
    ]
    for msgid in sorted(RU_MESSAGES):
        msgstr = RU_MESSAGES[msgid]
        lines.append(f'msgid "{_po_escape(msgid)}"')
        lines.append(f'msgstr "{_po_escape(msgstr)}"')
        lines.append("")
    RU_PO.write_text("\n".join(lines), encoding="utf-8")


def compile_mo() -> None:
    subprocess.run(
        ["msgfmt", "-o", str(RU_MO), str(RU_PO)],
        check=True,
    )


def main() -> int:
    write_po()
    write_en_po()
    compile_mo()
    print(f"Wrote {RU_PO}, {EN_US_PO}, and {RU_MO}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
