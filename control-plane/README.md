# HomeLab Control Plane

Отдельная панель управления контейнерами для этого сервера. Не входит в
основной `docker-compose.yml` и не меняет текущий стек без отдельного решения.

## Текущий этап

Сейчас подготовлена **офлайн-подсистема образов**:

- каталог 10 приложений;
- 14 образов, включая multi-container Paperless-ngx;
- `prefetch-images.sh` — скачивает OCI-образы на HDD2, **не загружая их в Docker**;
- `load-images.sh` — загружает образы в Docker позже, после апгрейда;
- `verify-images.sh` — проверяет целостность OCI-архивов.

Сама панель будет собираться следующим этапом, на основе этого каталога и
следующих решений.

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

## Быстрый старт (когда сервер включён)

```bash
sudo apt update
sudo apt install -y skopeo

cd ~/auto-homelib
sudo bash control-plane/scripts/prefetch-images.sh
```

По умолчанию образы сохраняются в:

```text
/mnt/hdd2/docker/offline-images/
```

Проверить:

```bash
sudo bash control-plane/scripts/verify-images.sh
```

Позже, после апгрейда:

```bash
sudo bash control-plane/scripts/load-images.sh
```

`prefetch-images.sh` **не запускает контейнеры** и не вызывает `docker pull`.
Он только раскладывает OCI-образы по каталогам.

## Каталог

[`catalog/apps.json`](catalog/apps.json) — 10 приложений:

- Dozzle;
- Uptime Kuma;
- Vaultwarden;
- Gitea;
- Paperless-ngx;
- Jellyfin;
- Linkding;
- FreshRSS;
- IT-Tools;
- MinIO.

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
├── scripts/
│   ├── prefetch-images.sh
│   ├── load-images.sh
│   └── verify-images.sh
├── docs/
│   └── PREFETCH.md
└── README.md
```

## Что будет дальше

1. Спецификация manifest'а и API панели.
2. Backend: FastAPI + SQLite + Docker socket proxy.
3. Frontend: каталог, поиск, read-only статусы, логи.
4. Установка приложений с лимитами RAM и защитой core-контейнеров.
5. Проверка обновлений и ручной откат.
6. Скрипты `preflight`, `install`, `rollback`.

## Безопасность

- образы только из закреплённого каталога;
- панель не получает прямой `/var/run/docker.sock`;
- для Docker API будет использоваться socket-proxy с allowlist;
- панель требует пароль;
- core-контейнеры (`nginx`, `glances`, `tileserver`) будут защищены от
  выключения через панель.
