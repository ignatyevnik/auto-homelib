# HomeLab Control Plane — portfolio notes

## Что это

Отдельная self-hosted панель управления Docker-приложениями для домашнего
сервера. Не заменяет Portainer и не является ещё одним compose-файлом: это
контролируемый каталог приложений с установкой, лимитами ресурсов, read-only
импортом существующих контейнеров, логами и ручными обновлениями с откатом.

Проект вырос из реального home-lab: Ubuntu Server, Docker Compose, несколько
HDD, Immich, Calibre-Web, Navidrome, TileServer-GL и слабый по современным
меркам Xeon на 16 ГБ RAM.

## Проблема

В домашнем сервере быстро накапливаются десятки контейнеров. Управление ими
через `docker compose` и `docker ps` перестаёт быть удобным:

- непонятно, какие приложения установлены и какие порты заняты;
- легко случайно сломать core-стек;
- нет единого места для логов;
- обновления делаются вручную и без отката;
- новые приложения ставятся копированием compose-файлов;
- нет учёта RAM/диска.

Control Plane решает это как **управляемый каталог**, а не как «кнопка запуска
любого образа из интернета».

## Ключевые решения

### 1. Только курируемый каталог

Каждое приложение описывается manifest'ом:

- id, название, категория, описание;
- образы и роли;
- минимальная RAM и диск;
- порты;
- volumes;
- environment;
- healthcheck;
- install-рецепт;
- признаки `requires_upgrade`, `protected`.

Нет произвольного YAML от пользователя и нет поиска по всему Docker Hub.
Это резко уменьшает риск supply-chain-атак и случайного `privileged`.

### 2. Read-only по умолчанию

Панель запускается в режиме наблюдения:

- видит все контейнеры;
- показывает статусы, порты, проекты;
- **не управляет** core-контейнерами;
- существующие контейнеры можно импортировать только как read-only;
- управление доступно только приложениям, установленным самой панелью.

### 3. Docker socket proxy

Панель не получает `/var/run/docker.sock`. Используется
`tecnativa/docker-socket-proxy` с allowlist:

- containers;
- images;
- networks;
- volumes;
- events;
- info/version;
- POST разрешён, exec/system/swarm выключены.

### 4. Отдельный compose-проект на приложение

Каждое установленное приложение получает:

```text
homelab-app-<id>
```

Это позволяет:

- независимо обновлять приложение;
- не перезапускать core-стек;
- иметь отдельные лимиты RAM/CPU;
- хранить данные в `/mnt/hdd2/docker/apps/<id>`;
- откатывать обновление по digest.

### 5. Ручные обновления

- проверка digest через `skopeo`;
- без автообновлений;
- backup текущего compose;
- `compose.rollback.json` с предыдущим digest;
- healthcheck после обновления;
- автоматический откат при ошибке;
- retention старых backup-каталогов.

## Архитектура

```text
nginx :24
  /apps/       -> Control Plane :8095
  /api/control-plane/ -> :8095/api/

Control Plane (FastAPI, systemd)
  SQLite
  Docker CLI через socket-proxy :2375
  per-app compose в /var/lib/homelab-control-plane/apps

socket-proxy
  allowlist Docker API

managed apps
  homelab-app-<id>
  /mnt/hdd2/docker/apps/<id>
```

## Стек

- Python 3.11+;
- FastAPI;
- SQLite;
- httpx;
- Docker Compose;
- nginx;
- systemd;
- vanilla JS/CSS (без сборки frontend);
- skopeo для OCI/registry.

## Безопасность

- пароль на панель, без 2FA (осознанное решение для LAN);
- Argon2-подобный scrypt-хеш;
- HttpOnly + SameSite cookie;
- CSRF-токен на POST/DELETE;
- rate limit на login;
- setup token при первом запуске;
- панель не управляет core-контейнерами;
- импорт существующих контейнеров read-only;
- секреты приложений генерируются и лежат в файлах с ограниченными правами;
- порт 8095 не открывается в UFW, доступ через nginx `/apps/`.

## Что уже реализовано

- каталог 10 приложений;
- предзагрузка OCI-образов на HDD2 без Docker;
- install/start/stop/restart managed-приложений;
- autostart только включённых приложений;
- Paperless-ngx (5 сервисов) и MinIO;
- проверка обновлений;
- ручное обновление с backup/rollback;
- импорт существующих контейнеров;
- просмотр логов контейнеров;
- тесты backend;
- deployment через socket-proxy/systemd/nginx;
- install/rollback скрипты.

## Что показывает проект как портфолио

- проектирование API и модели данных;
- безопасная работа с Docker;
- понимание Compose, cgroups-лимитов, volumes, healthcheck;
- auth/CSRF/rate limit;
- деплой через systemd и nginx;
- миграции SQLite без ORM;
- тесты без реального Docker;
- документация и осознанные компромиссы.

## Скриншоты для портфолио

Рекомендуемые кадры:

1. `/apps/` — каталог с поиском и карточками.
2. Read-only баннер и таблица контейнеров.
3. Модальное окно логов.
4. Карточка установленного приложения с кнопками start/stop/update.
5. `docker compose ps` с `homelab-app-*`.
6. `journalctl -u homelab-control-plane`.

Скриншоты пока не добавлены: панель ещё не запускалась на сервере.

## Roadmap

1. Реальная проверка на сервере.
2. Quota/cleanup для appdata.
3. WebSocket/SSE для логов в реальном времени.
4. Импорт карточек существующих сервисов на основной дашборд.
5. Автоматическая проверка обновлений по расписанию (без auto-apply).
6. Более полный frontend: детали приложения, volumes, health, ресурсы.
7. CI: pytest, ruff, shellcheck, frontend syntax check.

## Быстрый запуск

```bash
cd ~/auto-homelib
git pull

sudo bash control-plane/scripts/preflight.sh
sudo bash control-plane/scripts/install-panel.sh --dry-run
sudo bash control-plane/scripts/install-panel.sh
```

Открыть:

```text
http://<server>:24/apps/
```

Токен первого входа:

```bash
sudo cat /var/lib/homelab-control-plane/setup-token
```
