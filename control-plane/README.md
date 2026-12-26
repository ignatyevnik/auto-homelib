# HomeLab Control Plane

Отдельная панель управления контейнерами для этого сервера. Не входит в
основной `docker-compose.yml` и не меняет текущий стек без отдельного решения.

## Текущий этап

Сейчас подготовлены:

- **образы**: каталог 16 приложений, включая Prometheus + Grafana, OCI prefetch/load/verify;
- **backend**: FastAPI + SQLite + авторизация + read-only Docker;
- **frontend**: страница `/apps/` — setup/login, каталог, поиск, контейнеры, события;
- **установка**: 16 приложений каталога, включая multi-service Paperless-ngx и Prometheus + Grafana;
- **обновления**: проверка digest, ручное применение с backup/rollback;
- **импорт**: существующие контейнеры можно пометить в панели как imported (read-only);
- **логи**: SSE-просмотр логов контейнера с fallback на последние 200 строк;
- **хранение**: appdata quota, минимальный свободный диск, retention update-бэкапов;
- **deployment**: socket-proxy, systemd, nginx snippet, install/rollback;
- **документация**: архитектура, API, безопасность.

Сама установка Paperless-ngx, проверка обновлений и импорт existing — следующий этап.

`CONTROL_PLANE_ALLOW_INSTALL=false` по умолчанию. Установка включается вручную
после проверки read-only режима; существующие контейнеры при этом не
управляются.

Управление контейнерами (start/stop/restart из вкладки «Контейнеры») по умолчанию
тоже выключено: `CONTROL_PLANE_ALLOW_CONTAINER_ACTIONS=false`. При включении панель
может запускать и останавливать **любой** контейнер, кроме защищённых
(`CONTROL_PLANE_PROTECTED_CONTAINERS`, по умолчанию `homelab-socket-proxy,homelib-nginx`).
Приложения, установленные самой панелью, управляются через каталог — для них
кнопки во вкладке работают через compose и обновляют состояние в SQLite.

## Решения по панели

| Параметр | Решение |
|---|---|
| Порт | `8095` |
| Путь | `/apps/` через nginx |
| Авторизация | пароль, без 2FA |
| Пароль | задаётся вручную при первом входе |
| Стартовый режим | read-only для существующих контейнеров |
| Обновления | только ручные, с проверкой и откатом |
| Уведомления | внутри панели, без Telegram |
| Логи | ежедневная ротация, хранение 14 дней |
| Тяжёлые приложения | только после апгрейда RAM/SSD |
| Управление контейнерами | выключено по умолчанию (`CONTROL_PLANE_ALLOW_CONTAINER_ACTIONS`) |

## Быстрый старт после включения сервера

```bash
cd ~/auto-homelib
git pull

sudo apt update
sudo apt install -y skopeo

sudo bash control-plane/scripts/preflight.sh
sudo bash control-plane/scripts/install-panel.sh --dry-run
sudo bash control-plane/scripts/install-panel.sh
```

Образы:

```bash
sudo bash control-plane/scripts/prefetch-images.sh
sudo bash control-plane/scripts/verify-images.sh
```

После установки:

```text
http://192.168.1.38:24/apps/
```

Токен первого входа:

```bash
sudo cat /var/lib/homelab-control-plane/setup-token
```

Сброс пароля (если забыт):

```bash
sudo bash control-plane/scripts/reset-password.sh            # пользователь admin
sudo bash control-plane/scripts/reset-password.sh <username> # другой пользователь
```

Скрипт перезаписывает scrypt-хеш в SQLite, удаляет все сессии и перезапускает
панель (заодно сбрасывается rate limit входа). Отдельного экрана «сменить
пароль» в интерфейсе нет. При входе пароль можно показать кнопкой-«глазиком»
в поле — удобно, чтобы проверить раскладку и опечатки.

Откат:

```bash
sudo bash control-plane/scripts/rollback-panel.sh
```

## Что устанавливается

- `homelab-socket-proxy` на `127.0.0.1:2375`;
- backend в `/opt/homelab-control-plane`;
- systemd `homelab-control-plane.service`;
- nginx snippet `nginx/conf.d/control-plane.conf`;
- SQLite и setup token в `/var/lib/homelab-control-plane`.

Каталоги приложений создаются с правами `0755`, а тома приложений — `0777`:
контейнеры внутри работают под разными UID (gitea — `git/1000`, paperless — `999`),
а панель запущена не от root и не может менять владельца. Без этого, например,
gitea падает с `permission denied` на `/data/gitea/conf/app.ini`.

Core-контейнеры, `homelib.service` и данные приложений не изменяются.
Nginx пересоздаётся только чтобы подхватить новый `conf.d` mount.

Бэкенд слушает `0.0.0.0:8095`, чтобы nginx в контейнере мог достучаться до
хоста через `host.docker.internal`. Порт 8095 не открывается в UFW; доступ
идёт через `/apps/` на порту 24.


## Каталог

[`catalog/apps.json`](catalog/apps.json) — 16 приложений:

- Dozzle;
- Uptime Kuma;
- Vaultwarden;
- Gitea;
- Paperless-ngx;
- Jellyfin;
- Linkding;
- FreshRSS;
- IT-Tools;
- ASKA Dedicated Server;
- Valheim Dedicated Server;
- Prometheus + Grafana (метрики хоста и контейнеров).
- Mealie (рецепты и меню);
- Grocy (домашние запасы);
- Actual Budget (семейный бюджет);
- Stirling PDF (инструменты для PDF).

Для стека мониторинга конфиги и инструкция лежат в [`catalog/monitoring/`](catalog/monitoring/README.md).

Поля `min_ram_mb`, `disk_gb`, `requires_upgrade` будут использоваться панелью
для блокировки установки на текущих 16 ГБ.

## Почему OCI, а не `docker pull`

`docker pull` складывает слои в `/var/lib/docker` на SSD 240 ГБ. Даже без
запуска контейнеров это занимает место. OCI-архивы на HDD2:

- не расходуют Docker-хранилище;
- не запускают контейнеры;
- переносятся на другую машину;
- проверяются по digest;
- загружаются в Docker одной командой позже.

## Структура

```text
control-plane/
├── catalog/
│   └── apps.json
├── backend/
│   ├── app/
│   ├── tests/
│   └── requirements.txt
├── deploy/
│   ├── docker-compose.socket-proxy.yml
│   ├── env.example
│   ├── nginx/control-plane.conf
│   ├── systemd/homelab-control-plane.service
│   └── logrotate/homelab-control-plane
├── scripts/
│   ├── prefetch-images.sh
│   ├── load-images.sh
│   ├── verify-images.sh
│   ├── preflight.sh
│   ├── install-panel.sh
│   └── rollback-panel.sh
├── docs/
│   ├── PREFETCH.md
│   ├── ARCHITECTURE.md
│   └── PORTFOLIO.md
└── README.md
```

## Что будет дальше

1. Квоты диска и автоочистка appdata.
2. SSE-логи в реальном времени.
3. Карточки импортированных сервисов на основном дашборде.
4. Скриншоты и демо для портфолио.

## Безопасность

- образы только из закреплённого каталога;
- панель не получает прямой `/var/run/docker.sock`;
- для Docker API будет использоваться socket-proxy с allowlist;
- панель требует пароль;
- core-контейнеры (`nginx`, `glances`, `tileserver`) будут защищены от
  выключения через панель.
