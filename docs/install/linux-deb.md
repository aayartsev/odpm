# Debian / Ubuntu (.deb)

Рекомендуемый способ на Linux. Полная таблица платформ: [Установка odpm (все платформы)](README.md) · документация stable: [4.7.0](https://aayartsev.github.io/odpm/stable/install/linux-deb/).

## Установка через APT (обновления `apt upgrade`)

После [релизного тега](https://github.com/aayartsev/odpm/releases) odpm публикует подписанный репозиторий на GitHub Pages (`https://aayartsev.github.io/odpm/apt/`).

### Ключ репозитория (один раз)

Бинарный keyring для `signed-by=` (готов для `/usr/share/keyrings/`):

```bash
sudo curl -fsSL https://aayartsev.github.io/odpm/apt/odpm-archive-keyring.gpg \
  -o /usr/share/keyrings/odpm-archive-keyring.gpg
```

Проверка:

```bash
sudo gpg --no-default-keyring \
  --keyring /usr/share/keyrings/odpm-archive-keyring.gpg \
  --list-keys
# ожидается: 03040028F53D7AB8  Alexander Yartsev
```

### Stable (рекомендуется для production)

Ветка **`stable`** — сейчас odpm **4.7.0** (тег `v4.7.0`, без `-rc`/`-beta`):

```bash
echo 'deb [signed-by=/usr/share/keyrings/odpm-archive-keyring.gpg] https://aayartsev.github.io/odpm/apt stable main' | sudo tee /etc/apt/sources.list.d/odpm.list

sudo apt update
sudo apt install odpm
odpm --version
# ожидается: odpm version: 4.7.0 (short_sha, YYYY-MM-DD)
```

### Предварительные версии (архив)

Текущая beta: [4.8.0-beta](https://aayartsev.github.io/odpm/4.8.0-beta/install/linux-deb/). Архив инструкций для beta: [4.7.0-beta](https://aayartsev.github.io/odpm/4.7.0-beta/install/linux-deb/) · [4.6.0-beta](https://aayartsev.github.io/odpm/4.6.0-beta/install/linux-deb/) · [4.5.0-beta](https://aayartsev.github.io/odpm/4.5.0-beta/install/linux-deb/) · [4.4.3-beta](https://aayartsev.github.io/odpm/4.4.3-beta/install/linux-deb/) · [4.4.2-beta](https://aayartsev.github.io/odpm/4.4.2-beta/install/linux-deb/).

Ветка **`testing`** в APT содержит pre-release (сейчас **4.8.0-beta**; архив **4.7.0-beta**).

Обновление при следующих релизах:

```bash
sudo apt update && sudo apt upgrade odpm
```

## Установка вручную (.deb с GitHub Releases)

Скачайте `odpm_*_all.deb` из [GitHub Releases](https://github.com/aayartsev/odpm/releases) для нужного тега (`v4.7.0` — stable, `v4.8.0-beta` — testing, `v4.7.0-beta` — архив testing, `v4.6.0` — архив stable, `v4.6.0-beta` — архив testing, `v4.5.0` — архив stable, `v4.5.0-beta` — архив testing, `v4.4.3` — архив stable, `v4.4.3-beta` — архив testing, `v4.4.2-beta` — архив beta) или соберите локально:

```bash
./scripts/build_deb.sh
sudo apt install ./dist/odpm_*_all.deb
odpm --version
```

Сверяйте контрольную сумму из `SHA256SUMS` релиза.

## Зависимости пакета

- **Depends:** `python3 (>= 3.10)`, `python3-packaging`, `python3-jsonschema`, `python3-pluggy`, `python3-ruamel.yaml`, `python3-typing-extensions`, `git`
- **Recommends:** Docker (`docker.io` / `moby-engine`)
- Без PyPI runtime-зависимостей

Пакет ставит `/usr/bin/odpm`, шаблоны и i18n в `python3/dist-packages`.

## Дальше

[Локальная разработка с нуля](../getting-started/local-dev-from-scratch.md)
