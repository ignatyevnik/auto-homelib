# Control Plane Backend

Каркас панели на FastAPI. Работает в read-only режиме: показывает каталог,
существующие контейнеры и события, но не устанавливает и не останавливает
приложения.

## Что уже есть

- FastAPI + OpenAPI (`/docs`);
- SQLite;
- первичная настройка по одноразовому токену;
- вход по паролю, без 2FA;
- сессии в HttpOnly cookie + CSRF;
- rate limit на вход;
- каталог приложений с поиском;
- блокировка приложений, требующих апгрейда;
- установка 8 single-container приложений;
- start/stop/restart только для приложений, установленных панелью;
- автозагрузка установленных приложений при старте панели;
- read-only список контейнеров через Docker API;
- журнал событий;
- тесты.

## Установка для разработки

```bash
cd control-plane/backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Запуск:

```bash
export CONTROL_PLANE_DATA_DIR=/tmp/control-plane
export CONTROL_PLANE_SETUP_TOKEN=dev-token
export DOCKER_HOST=tcp://127.0.0.1:23750
# Кнопки start/stop/restart во вкладке «Контейнеры»:
export CONTROL_PLANE_ALLOW_CONTAINER_ACTIONS=true
export CONTROL_PLANE_PROTECTED_CONTAINERS=homelab-socket-proxy,homelib-nginx

uvicorn app.main:app --host 127.0.0.1 --port 8095 --reload
```

Первый вход:

```text
GET /api/auth/status
POST /api/auth/setup
```

Токен берётся из `CONTROL_PLANE_SETUP_TOKEN` или файла
`$CONTROL_PLANE_DATA_DIR/setup-token`.

Пароль задаётся при setup, не хранится в конфиге.

## API

```text
GET  /healthz
GET  /api/auth/status
POST /api/auth/setup
POST /api/auth/login
POST /api/auth/logout
GET  /api/auth/me
GET  /api/apps?q=&category=
GET  /api/apps/{id}
GET  /api/containers
POST /api/containers/{id}/start
POST /api/containers/{id}/stop
POST /api/containers/{id}/restart
POST /api/containers/{id}/import
DELETE /api/containers/{id}/import
GET  /api/containers/{id}/logs
GET  /api/containers/{id}/logs/stream
GET  /api/storage
POST /api/apps/{id}/cleanup
GET  /api/events
GET  /api/settings
POST /api/apps/{id}/install
POST /api/apps/{id}/start
POST /api/apps/{id}/stop
POST /api/apps/{id}/restart
POST /api/apps/{id}/update/check
POST /api/apps/{id}/update/apply
```

Все `/api/*`, кроме auth/health, требуют сессию. POST дополнительно требует
`X-CSRF-Token`.

## Тесты

```bash
cd control-plane/backend
python -m pytest tests -q
```

Тесты не требуют Docker: `/api/containers` проверяется только на недоступность
Docker API.

## Docker API

Панель не использует `/var/run/docker.sock` напрямую. В deployment будет
`docker-socket-proxy` на `127.0.0.1:2375` с allowlist:

- containers;
- images;
- networks;
- volumes;
- events;
- info/version;
- POST разрешён, exec выключен.

## Ограничения текущего каркаса

- установка доступна для всех 10 приложений каталога: 8 single-container и
  multi-service Paperless-ngx/MinIO;
- Paperless-ngx и MinIO требуют апгрейда RAM/SSD;
- проверка обновлений и применение с откатом — для managed приложений;
- импорт существующих контейнеров в read-only реализован;
- импортированные контейнеры не управляются панелью;
- frontend показывает логи контейнеров (SSE, fallback — последние 200 строк);
- appdata quota и минимальный свободный диск проверяются при установке;
- старые update-бэкапы чистятся по retention.

`CONTROL_PLANE_ALLOW_INSTALL=false` по умолчанию. После теста в read-only
включите `true`, и установка станет доступна; существующие контейнеры всё
равно не попадут под управление.

Следующий этап: update-check, обновление с откатом и импорт existing.
