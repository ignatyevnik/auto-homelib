# Control Plane — архитектура и спецификация

Статус: **проектирование**. Подсистема предзагрузки образов уже подготовлена;
backend/frontend панели ещё не реализованы.

## 1. Цели

- каталог приложений с поиском;
- установка/удаление/старт/стоп контейнеров;
- карточки на основном дашборде;
- автозагрузка только включённых приложений;
- ручное обновление с проверкой и откатом;
- логи установки и событий;
- read-only режим для существующего стека на старте;
- защита core-контейнеров;
- пригодность как portfolio-проект: тесты, документация, OpenAPI.

## 2. Компоненты

```text
nginx (:24)
  /            -> dashboard.html
  /apps/       -> control-plane backend :8095
  /api/apps/   -> control-plane backend :8095

control-plane backend (FastAPI, host systemd)
  SQLite: /var/lib/homelab-control-plane/control.db
  Docker API: tcp://127.0.0.1:2375 (socket-proxy)

docker-socket-proxy
  allowlist: containers, images, networks, volumes, events, info
  POST enabled (create/start/stop), exec disabled

managed apps
  compose project per app: homelab-app-<id>
  appdata: /mnt/hdd2/docker/apps/<id>
  logs:    /mnt/hdd2/docker/apps/logs/<id>
```

Панель не запускается в том же compose-проекте, что и core-стек. Это позволяет
обновлять/ломать панель, не затрагивая nginx, Immich, Calibre и карту.

## 3. Режимы

### observe (по умолчанию)

- читает список контейнеров;
- показывает статусы;
- **не** меняет существующие контейнеры;
- может устанавливать новые приложения из каталога (если разрешено профилем);
- не удаляет volumes.

### manage

- включается вручную после проверки;
- разрешает start/stop/restart для принятых контейнеров;
- core-контейнеры остаются `protected`.

## 4. Профиль оборудования

Файл `settings` или `hardware.json`:

```json
{
  "ram_mb": 16384,
  "reserve_mb": 4096,
  "max_app_ram_mb": 10240,
  "upgrade_pending": true
}
```

Правила:

- сумма `min_ram_mb` установленных приложений + резерв не больше `ram_mb`;
- при `upgrade_pending=true` приложения с `requires_upgrade=true` не ставятся;
- при 16 ГБ разрешены только лёгкие приложения, если пользователь явно не
  отключит защиту.

После апгрейда профиль меняется на 32768 и `upgrade_pending=false`.

## 5. Manifest приложения

Каталог уже использует JSON. Для установки будет расширен:

```json
{
  "id": "dozzle",
  "name": "Dozzle",
  "image": "amir20/dozzle:v11.6.0",
  "min_ram_mb": 64,
  "requires_upgrade": false,
  "port": 8088,
  "volumes": [
    {"host": "/mnt/hdd2/docker/apps/dozzle", "container": "/data"}
  ],
  "environment": {},
  "healthcheck": {"url": "http://127.0.0.1:8088/"},
  "readonly": false,
  "protected": false,
  "autostart": false
}
```

Многосервисные приложения (Paperless) получают `services` и общий compose.

## 6. API

```text
GET    /api/health
GET    /api/auth/status
POST   /api/auth/setup          first-run token + password
POST   /api/auth/login
POST   /api/auth/logout
GET    /api/apps                catalog + installed state
GET    /api/apps/{id}
POST   /api/apps/{id}/install
POST   /api/apps/{id}/start
POST   /api/apps/{id}/stop
POST   /api/apps/{id}/restart
DELETE /api/apps/{id}           without volume deletion by default
GET    /api/containers          read-only Docker view
GET    /api/events              paginated event log
GET    /api/events/stream       SSE
GET    /api/apps/{id}/logs
POST   /api/apps/{id}/update/check
POST   /api/apps/{id}/update/apply
GET    /api/settings
PUT    /api/settings
```

Все POST/DELETE требуют `X-CSRF-Token` и активную сессию.

## 7. База данных

```sql
users(id, username, password_hash, created_at)
sessions(token_hash, user_id, csrf_token, expires_at, created_at, ip)
apps(id, name, image, installed, enabled, autostart, state, updated_at)
events(id, ts, app_id, level, action, message, meta_json)
settings(key, value)
```

Пароль: `hashlib.scrypt` с солью, без внешних зависимостей.
Сессии: случайный токен, в БД хранится SHA-256; cookie HttpOnly + SameSite=Lax.

## 8. Установка приложения

1. Проверить каталог и `requires_upgrade`.
2. Проверить RAM/диск/порт.
3. Проверить, что образ загружен (`docker image inspect`).
4. Создать каталоги appdata.
5. Сгенерировать `compose.yml` в `/var/lib/homelab-control-plane/apps/<id>/`.
6. Запустить `docker compose -p homelab-app-<id> up -d`.
7. Ждать healthcheck.
8. При ошибке — остановить, записать событие, оставить данные.
9. Добавить карточку на дашборд.

## 9. Обновление

- проверить digest в registry;
- показать версию, размер, тип (patch/minor/major);
- проверить RAM/диск/порты;
- сохранить compose и текущий digest;
- загрузить новый образ;
- пересоздать контейнер;
- healthcheck;
- при ошибке — вернуть предыдущий digest/compose.

Автообновление отсутствует.

## 10. Автозагрузка

- `homelib.service` — core-стек, как сейчас;
- `homelab-control-plane.service` — панель;
- панель при старте поднимает только `enabled=1 AND autostart=1`;
- core-контейнеры не управляются панелью.

## 11. Логи

- JSONL: `/mnt/hdd2/docker/apps/logs/<id>/events-YYYYMMDD.log`;
- установка: `install-YYYYMMDD.log`;
- logrotate:
  ```text
  daily
  rotate 14
  compress
  missingok
  notifempty
  copytruncate
  ```
- Docker json-file: `max-size: 10m`, `max-file: 3`.

## 12. Безопасность

- socket-proxy вместо прямого Docker socket;
- allowlist endpoint'ов;
- `exec` выключен;
- только каталог, не произвольный compose;
- запрет `privileged`, `network_mode: host`, mount `/`;
- пароль + rate limit + CSRF;
- панель только LAN/VPN;
- HTTPS обязателен, если панель доступна не только с localhost;
- core-контейнеры `protected`.

## 13. Этапы

1. **Образы** — сделано: каталог, prefetch/load/verify.
2. **Backend MVP** — auth, catalog, read-only containers, events.
3. **Frontend MVP** — `/apps/`, поиск, статусы, логи.
4. **Установка** — compose per app, RAM limits, healthcheck.
5. **Автозагрузка и dashboard** — карточки, API.
6. **Обновления** — check, apply, rollback.
7. **Тесты и документация** — pytest, OpenAPI, screenshots.

## 14. Что не входит

- Telegram-уведомления;
- 2FA;
- автообновления;
- произвольные образы из Docker Hub;
- Kubernetes/Swarm;
- управление LXC/VM, как в Proxmox.
