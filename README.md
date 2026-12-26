# 🏠 HomeLab Control Plane v4

**Автономная домашняя платформа: библиотека, оффлайн-карты, фото, музыка, заметки, файлы, мониторинг и Control Plane для управления контейнерами.**
Работает в локальной сети без облака. Core-стек разворачивается через Docker Compose; Control Plane ставится отдельно и не меняет существующие сервисы.

[Лицензия: MIT](LICENSE) · [Control Plane](control-plane/README.md) · [Карты](MAPS.md) · [Calibre](CALIBRE.md) · [Фотографии](PHOTOS.md) · [Penpot](#дизайн-penpot-опционально) · [ASKA](ASKA.md) · [Портфолио](control-plane/docs/PORTFOLIO.md)

> **English:** A self-hosted, offline-first home lab with books, Wikipedia, maps, music, photos, notes, file manager, monitoring and a custom Control Plane for Docker applications. Docker Compose based; designed for a LAN-only home server.

---

## Содержание

- [Что внутри](#что-внутри)
- [Быстрый старт](#быстрый-старт)
- [Требования](#требования)
- [Сервисы и доступ](#сервисы-и-доступ)
- [Диски и структура](#диски-и-структура)
- [Установка](#установка)
- [Автозапуск при загрузке](#автозапуск-при-загрузке)
- [Обслуживание](#обслуживание)
- [Карты](#карты)
- [Мониторинг](#мониторинг)
- [Control Plane](#control-plane)
- [Converter](#converter)
- [Фотографии (опционально)](#фотографии-опционально)
- [Дизайн (Penpot, опционально)](#дизайн-penpot-опционально)
- [3D-принтер](#3d-принтер)
- [Темы дашборда](#темы-дашборда)
- [Безопасность](#безопасность)
- [Диагностика](#диагностика)
- [Лицензия](#лицензия)
- [Changelog](#changelog)

---

## Что внутри

| Возможность | Реализация |
|---|---|
| Книги | Calibre-Web, каталог на HDD1 |
| Оффлайн-Википедия | Kiwix + ZIM-файлы на HDD1 |
| Оффлайн-карты | TileServer-GL + собственный стиль, данные на HDD2 |
| Музыка | Navidrome, потоковая передача в браузере и клиентах |
| Заметки | Trilium с иерархией и резервными копиями |
| Файлы | FileBrowser: HDD1 и HDD2 |
| Задачи и данные | CyberChef, Glances |
| Мониторинг | Дашборд: CPU/GPU/RAM/LOAD, частота CPU, диски, статусы сервисов |
| Control Plane | Каталог приложений, установка, start/stop, обновления, импорт и логи контейнеров |
| Converter | Документы и изображения → PDF/PNG/JPG/WebP/DOCX |
| Каталог приложений | 13 приложений, включая Prometheus + Grafana, OCI-предзагрузка образов на HDD2 |
| 3D-печать | Живой статус Moonraker: прогресс, температуры, пауза/отмена; ссылка на Fluidd |
| Фотографии | Опциональный Immich (отдельный compose-файл) |
| Дизайн | Опциональный Penpot — аналог Figma (отдельный compose-файл) |
| Игровой сервер | Опциональный ASKA dedicated server (Alpine + Wine, отдельный compose) |
| DevAcademy | Локальная академия на :8091 |

Проект не требует облака, аккаунтов и внешних API. Всё работает по локальной сети.

---

## Быстрый старт

```bash
# 1. Код
git clone https://github.com/ignatyevnik/auto-homelib.git
cd auto-homelib

# 2. Локальные настройки
cp .env.example .env
nano .env

# 3. Каталоги на дисках (если ещё не созданы)
sudo mkdir -p /mnt/hdd1/docker/{books,kiwix,music,downloads}
sudo mkdir -p /mnt/hdd2/docker/{trilium,filebrowser,maps,pmtiles,photos,penpot}
sudo chown -R 1000:1000 /mnt/hdd1/docker /mnt/hdd2/docker

# 4. Запуск
docker compose up -d --remove-orphans

# 5. Проверка
curl -s http://localhost:24/healthz
bash scripts/maps-doctor.sh
```

Открыть: **`http://IP-сервера:24/`**.

После первого запуска:

```bash
make hardware-api     # CPU/GPU/диски для дашборда
make boot-enable      # автозапуск при загрузке
```

### Control Plane (опционально)

```bash
# Проверка окружения
sudo bash control-plane/scripts/preflight.sh

# Установка панели: socket-proxy + systemd + nginx /apps/
sudo bash control-plane/scripts/install-panel.sh --dry-run
sudo bash control-plane/scripts/install-panel.sh

# Первый вход: токен и пароль
sudo cat /var/lib/homelab-control-plane/setup-token
```

Панель: **`http://IP:24/apps/`**. Подробности — в [control-plane/README.md](control-plane/README.md).

> Перед `make boot-enable` убедитесь, что `/mnt/hdd1` и `/mnt/hdd2` монтируются через `/etc/fstab`. Иначе юнит специально не запустит контейнеры, чтобы Docker не создал пустые каталоги на системном диске.

---

## Требования

| Компонент | Минимум | Рекомендуется |
|---|---|---|
| CPU | 2 ядра, x86_64 | 4+ ядра |
| RAM | 8 ГБ | 16 ГБ; 32 ГБ для каталога приложений и Immich+ML |
| Системный диск | 120 ГБ | 240 ГБ SSD; 1 ТБ для Docker/БД при активном Control Plane |
| HDD1 | 100 ГБ | 250+ ГБ: книги, ZIM, музыка |
| HDD2 | 100 ГБ | 250+ ГБ: карты, БД, Trilium, FileBrowser, фото |
| GPU | не требуется | для мониторинга `nvidia-smi` |
| ОС | Ubuntu 22.04/24.04 | Ubuntu 24.04 Server |

Проверка UID/GID (ожидается `1000`):

```bash
id -u
id -g
```

---

## Сервисы и доступ

| Сервис | Адрес | Назначение | Вход |
|---|---|---|---|
| **Дашборд** | `http://IP:24/` | Портал, мониторинг, карта | — |
| **FileBrowser** | `http://IP:8082/` | Файловый менеджер | `admin / homelib2024` |
| **Calibre-Web** | `http://IP:8083/` | Электронная библиотека | `admin / admin123` |
| **Kiwix** | `http://IP:8084/` | Оффлайн-Википедия | — |
| **TileServer-GL** | `http://IP:8085/` | Оффлайн-карты | — |
| **CyberChef** | `http://IP:8087/` | Анализ данных | — |
| **Hardware API** | `http://IP:8089/api/hardware` | CPU/GPU/диски | — |
| **Navidrome** | `http://IP:8090/` | Музыка | `admin / homelib2024` |
| **Trilium** | `http://IP:24/notes/` | Заметки | `admin / homelib2024` |
| **Glances** | `http://IP:61208/` | Системный мониторинг | — |
| **Control Plane** | `http://IP:24/apps/` | Каталог, установка и управление приложениями | пароль панели |
| **Control Plane (direct)** | `http://IP:8095/` | Прямой доступ к панели | пароль панели |
| **DevAcademy** | `http://IP:8091/` | Локальная академия | аккаунт приложения |
| **Converter** | `http://IP:24/convert/` | Документы и изображения | пароль конвертера |
| **3D Printer** | `http://192.168.1.88/fluidd/` | Fluidd / Klipper + live-статус | — |
| **Photos** *(опционально)* | `http://IP:2283/` | Immich | регистрация |
| **Penpot** *(опционально)* | `http://IP:24/design/` | Дизайн и прототипы (аналог Figma) | регистрация |

**Общего пароля nginx больше нет.** FileBrowser требует свой вход; у Calibre-Web, Navidrome и Trilium остаются их собственные аккаунты — это внутренняя авторизация приложений, а не общий пароль портала.

---

## Диски и структура

```
HDD1 (/mnt/hdd1/docker)
├── books/        # Calibre-Web
├── kiwix/        # ZIM + library.xml
├── music/        # Navidrome
└── downloads/    # временные загрузки

HDD2 (/mnt/hdd2/docker)
├── maps/         # конфиги и дополнительные файлы карт
├── pmtiles/      # .mbtiles / .pmtiles
├── offline-images/ # OCI-образы для Control Plane (prefetch)
├── apps/         # данные приложений Control Plane
├── trilium/      # заметки
├── filebrowser/  # база файлового менеджера
├── photos/       # оригиналы Immich (если включён)
├── immich/       # Postgres Immich (если включён)
└── penpot/       # Postgres и ассеты Penpot (если включён)

SSD
├── ~/auto-homelib/                  # репозиторий, конфиги, стили, дашборд
├── /opt/homelab-control-plane/      # backend панели
└── /var/lib/homelab-control-plane/  # SQLite, setup-token, update-бэкапы
```

Карты устроены так: **большие архивы лежат на HDD2**, а маленькие `config.json` и `style.json` — в репозитории и монтируются в `/config` контейнера TileServer. Это позволяет версионировать настройки и не трогать данные на дисках.

> Все пути в `docker-compose.yml` заданы явно. Если меняете раскладку дисков — правьте compose и `hardware-api.py`, а не только переменные `.env`.

---

## Установка

### 1. Docker и базовые пакеты

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y docker.io docker-compose-plugin git curl wget make
sudo usermod -aG docker "$USER"
newgrp docker
sudo systemctl enable --now docker
```

### 2. Клонирование и `.env`

```bash
git clone https://github.com/ignatyevnik/auto-homelib.git
cd auto-homelib
cp .env.example .env
nano .env
```

`.env` нужен для `SERVER_IP` и пароля FileBrowser. Пути к дискам в текущем compose заданы напрямую.

### 3. Монтирование HDD через `/etc/fstab`

Это важно для автозапуска и сохранности данных. Пример:

```bash
sudo blkid /dev/sdb1 /dev/sdc1
```

```fstab
UUID=xxxx-xxxx  /mnt/hdd1  ext4  defaults,nofail  0  2
UUID=yyyy-yyyy  /mnt/hdd2  ext4  defaults,nofail  0  2
```

```bash
sudo systemctl daemon-reload
sudo mount -a
mountpoint /mnt/hdd1 && mountpoint /mnt/hdd2
```

Если диски уже были смонтированы вручную, перенесите параметры из `mount`/`blkid` в fstab.

### 4. Каталоги

```bash
sudo mkdir -p /mnt/hdd1/docker/{books,kiwix,music,downloads}
sudo mkdir -p /mnt/hdd2/docker/{trilium,filebrowser,maps,pmtiles,photos,penpot}
sudo chown -R 1000:1000 /mnt/hdd1/docker /mnt/hdd2/docker
```

### 5. Запуск стека

```bash
docker compose up -d --remove-orphans
docker compose ps
```

Проверка:

```bash
curl -s http://localhost:24/healthz
curl -s http://localhost:24/maps/health
```

### 6. Kiwix (отдельный контейнер)

Kiwix запускается отдельно от compose:

```bash
docker rm -f homelib-kiwix 2>/dev/null || true
mkdir -p /mnt/hdd1/docker/kiwix
cat > /mnt/hdd1/docker/kiwix/library.xml <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<library version="20110515">
</library>
EOF

docker run -d \
  --name homelib-kiwix \
  -p 8084:8080 \
  -v /mnt/hdd1/docker/kiwix:/data \
  --restart unless-stopped \
  ghcr.io/kiwix/kiwix-tools:latest \
  kiwix-serve --port=8080 --nolibrarybutton --library /data/library.xml
```

ZIM-файлы кладутся в `/mnt/hdd1/docker/kiwix/`, после чего контейнер перезапускается.

### 7. Hardware API (CPU/GPU/диски)

```bash
make hardware-api
curl -s http://localhost:8089/api/hardware
```

Если сервис уже был установлен старой версией, `make hardware-api` заменит файл и перезапустит его. При другом имени пользователя поправьте `User=` в `/etc/systemd/system/hardware-api.service`.

### 8. Автозапуск

```bash
make boot-enable
systemctl status homelib.service
```

Подробнее — в разделе [Автозапуск](#автозапуск-при-загрузке).

---

## Автозапуск при загрузке

`make boot-enable` устанавливает:

- `/etc/systemd/system/homelib.service` — запускает `docker compose up -d` после Docker и проверки HDD;
- drop-in для Docker `/etc/systemd/system/docker.service.d/homelib-mounts.conf` — Docker ждёт монтирования `/mnt/hdd1` и `/mnt/hdd2`;
- включает Docker в автозапуск.

Юнит также:

- стартует `homelib-kiwix`, если контейнер существует;
- запускает Immich, если рядом есть `.env.immich`.
- запускает Penpot, если рядом есть `.env.penpot`.

Проверка:

```bash
systemctl status homelib.service
journalctl -u homelib.service -n 80 --no-pager
```

Если репозиторий лежит не в `/home/malkavlib/auto-homelib`:

```bash
sudo nano /etc/systemd/system/homelib.service
# WorkingDirectory=/ваш/путь/auto-homelib
sudo systemctl daemon-reload
sudo systemctl restart homelib.service
```

Отключить:

```bash
sudo systemctl disable homelib.service
```

> Если HDD не смонтированы, юнит упадёт на `ExecStartPre` — это защита от создания пустых каталогов на системном диске. Исправьте fstab и запустите `sudo systemctl start homelib.service`.

---

## Обслуживание

### Makefile

```text
make help            # список команд
make start           # поднять стек
make stop            # остановить
make restart         # перезапустить
make status          # контейнеры, диски, порт
make logs            # логи (SERVICE=nginx)
make maps-doctor     # диагностика карт
make maps-status     # быстрый статус TileServer
make hardware-api    # обновить CPU/GPU/диски API
make boot-enable     # автозапуск
make photos-up       # запустить Immich
make photos-down     # остановить Immich
make penpot-up       # запустить Penpot
make penpot-down     # остановить Penpot
make penpot-logs     # логи Penpot
make penpot-status   # статус Penpot
make aska-up         # запустить ASKA dedicated server
make aska-down       # остановить ASKA
make aska-logs       # логи ASKA
make game-mode       # поставить watcher игрового режима
make game-status     # состояние игрового режима
make game-on         # принудительно освободить ресурсы
make game-off        # вернуть контейнеры
make fix-perms       # права на HDD
make clean           # очистка неиспользуемых образов
```

### Обновление

```bash
cd ~/auto-homelib
git pull origin main

docker compose pull
docker compose up -d --remove-orphans

docker exec homelib-nginx nginx -t
docker exec homelib-nginx nginx -s reload
```

После обновления конфигов карт:

```bash
docker compose restart tileserver nginx
```

### Резервное копирование

```bash
# Конфиги и небольшие БД
tar -czf ~/homelab-config-$(date +%Y%m%d).tar.gz \
  nginx tileserver docker-compose.yml .env navidrome/data calibre-web/config

# HDD1
sudo tar -czf ~/hdd1-$(date +%Y%m%d).tar.gz -C /mnt/hdd1/docker \
  books kiwix music

# HDD2
sudo tar -czf ~/hdd2-$(date +%Y%m%d).tar.gz -C /mnt/hdd2/docker \
  trilium filebrowser maps pmtiles
```

Бэкап лучше хранить на **другом физическом диске**. Для Immich — отдельные команды в [PHOTOS.md](PHOTOS.md).

---

## Карты

Кратко:

- данные: `/mnt/hdd2/docker/pmtiles/northwestern.mbtiles` (или `.pmtiles`);
- конфиг: [`tileserver/config.json`](tileserver/config.json);
- стиль: [`tileserver/styles/northwestern/style.json`](tileserver/styles/northwestern/style.json);
- проверка: `bash scripts/maps-doctor.sh`.

```bash
ls -lh /mnt/hdd2/docker/pmtiles/
docker compose restart tileserver nginx
bash scripts/maps-doctor.sh
```

Если планируешь использовать `.pmtiles`, сначала посмотри схему файла:

```bash
python3 scripts/pmtiles-info.py /mnt/hdd2/docker/pmtiles/russia.pmtiles
```

Скрипт покажет `tile_type`, зум и `vector_layers`. Для OpenMapTiles/tilemaker подходит текущий стиль; для Protomaps Basemap нужен отдельный Protomaps-стиль.

Стиль показывает POI цветными точками с подписями, номера домов (с zoom 16), номера дорог, подписи водоёмов и вершин.

Полноэкранная карта в отдельном окне: `http://IP:24/map.html`. Из дашборда — кнопка **ОТКРЫТЬ** в заголовке карты. В fullscreen-версии есть зум до 24, масштаб, полноэкранный режим, поиск адресов и сохранение позиции в URL (`?lat=...&lng=...&z=...`). Для поиска используется локальный OSM-индекс, который собирается из `russia.osm.pbf`.

Проверить вручную:

```bash
curl -s http://127.0.0.1:24/maps/styles.json
curl -sI http://127.0.0.1:24/maps/styles/northwestern/style.json
curl -s http://127.0.0.1:24/data/northwestern.json
```

Полная инструкция, причины прошлых ошибок, MBTiles/PMTiles и шрифты — в **[MAPS.md](MAPS.md)**.

---

## Мониторинг

Дашборд показывает:

- **CPU, RAM, LOAD, uptime** — из Glances;
- **GPU (загрузка, VRAM, температура)** — из `hardware-api` через `nvidia-smi`;
- **диски `/`, `/mnt/hdd1`, `/mnt/hdd2`** — из `hardware-api` (Glances в контейнере не видит хостовые HDD).

Установка/обновление:

```bash
make hardware-api
nvidia-smi
curl -s http://localhost:8089/api/hardware
```

Если GPU показывает `—`:

```bash
nvidia-smi
sudo systemctl status hardware-api
sudo journalctl -u hardware-api -n 30
```

Если диски пустые — проверьте, что `hardware-api` обновлён и HDD смонтированы (`df -h`).

Проверка API Glances:

```bash
curl -s http://localhost:24/api/glances/cpu
curl -s http://localhost:24/api/glances/fs
curl -s http://localhost:24/api/glances/gpu
```

---

## Control Plane

**Control Plane** — отдельная панель управления Docker-приложениями. Она не входит в основной `docker-compose.yml` и не меняет core-стек при установке.

### Возможности

- каталог 13 приложений с поиском;
- стек мониторинга Prometheus + Grafana + node_exporter + cAdvisor (приложение `prometheus`);
- установка приложений из курируемого каталога;
- удаление контейнеров приложений (образы и данные сохраняются);
- отдельный compose-проект на каждое приложение;
- start / stop / restart только для приложений, установленных панелью;
- автозагрузка включённых приложений;
- проверка обновлений по digest;
- ручное обновление с backup и откатом;
- импорт существующих контейнеров в read-only;
- просмотр логов через SSE;
- автообновление списка контейнеров каждые 10 секунд (когда открыта вкладка «Контейнеры»);
- appdata-квоты и минимальный свободный диск;
- read-only режим для core-контейнеров;
- пароль на панель, без 2FA.

### Архитектура

```text
nginx :24
  /apps/              -> Control Plane :8095
  /api/control-plane/ -> Control Plane :8095

Control Plane (FastAPI + SQLite, systemd)
  Docker CLI -> socket-proxy :2375
  /var/lib/homelab-control-plane
  /mnt/hdd2/docker/apps/<id>

socket-proxy
  allowlist Docker API, без прямого docker.sock
```

### Безопасность

- панель не получает `/var/run/docker.sock` напрямую;
- socket-proxy разрешает только containers/images/networks/volumes/events;
- core-контейнеры (`nginx`, `glances`, `tileserver`) защищены;
- импортированные контейнеры не управляются;
- установка по умолчанию выключена: `CONTROL_PLANE_ALLOW_INSTALL=false`;
- пароль задаётся вручную при первом входе;
- 8095 не открывается в UFW, доступ через `/apps/`.

### Установка

```bash
cd ~/auto-homelib
git pull

sudo bash control-plane/scripts/preflight.sh
sudo bash control-plane/scripts/install-panel.sh --dry-run
sudo bash control-plane/scripts/install-panel.sh
```

Первый вход:

```bash
sudo cat /var/lib/homelab-control-plane/setup-token
```

Открыть: **`http://IP:24/apps/`**.

### Предзагрузка образов

Образы можно скачать на HDD2, не загружая их в Docker и не запуская контейнеры:

```bash
sudo apt install -y skopeo
sudo bash control-plane/scripts/prefetch-images.sh
sudo bash control-plane/scripts/verify-images.sh
```

Позже, после апгрейда RAM/SSD:

```bash
sudo bash control-plane/scripts/load-images.sh
```

### Документация

- [control-plane/README.md](control-plane/README.md) — обзор и установка;
- [control-plane/docs/ARCHITECTURE.md](control-plane/docs/ARCHITECTURE.md) — API, БД, безопасность;
- [control-plane/docs/PREFETCH.md](control-plane/docs/PREFETCH.md) — образы;
- [control-plane/docs/PORTFOLIO.md](control-plane/docs/PORTFOLIO.md) — описание для портфолио.

### Ограничения

- установка приложений включается вручную;
- реальная проверка на сервере ещё не выполнена;
- SSE-логи и обновления требуют работающего Docker;
- Paperless-ngx и MinIO требуют апгрейда RAM/SSD.

---

## Converter

**Converter** — отдельный локальный сервис конвертации документов и изображений. Первый MVP: без видео и аудио.

Поддерживается:

- JPG/PNG/WebP/TIFF/BMP/GIF/HEIC → JPG/PNG/WebP/TIFF/PDF;
- DOCX/DOC/ODT/RTF/TXT/XLSX/XLS/ODS/PPTX/PPT/ODP → PDF;
- Markdown/HTML → DOCX;
- PDF → PNG (ZIP, до 20 страниц).

Движки:

- ImageMagick;
- LibreOffice headless;
- Pandoc;
- Poppler.

### Установка

```bash
cd ~/auto-homelib/converter
cp .env.example .env
nano .env          # задайте CONVERTER_PASSWORD

sudo bash scripts/install-converter.sh
```

Открыть:

```text
http://IP:24/convert/
```

Прямой адрес: `http://IP:8096/`.

### Ограничения MVP

- один worker, одна конвертация одновременно;
- максимум 200 МБ на файл;
- результаты удаляются через 24 часа;
- нет видео/аудио/OCR — следующий этап;
- PDF → PNG только первые 20 страниц;
- сложная вёрстка Office может отличаться.

### Интеграция

- карточка уже добавлена на дашборд;
- nginx-маршрут `/convert/`;
- в будущем — общий вход через Control Plane и управление как managed app.

---

## Фотографии (опционально)

Immich не входит в основной стек и не запускается вместе с ним.

```bash
cp .env.immich.example .env.immich
nano .env.immich

sudo mkdir -p /mnt/hdd2/docker/photos /mnt/hdd2/docker/immich/postgres
sudo chown -R 1000:1000 /mnt/hdd2/docker/photos /mnt/hdd2/docker/immich

make photos-up
```

- оригиналы: `/mnt/hdd2/docker/photos`;
- база: `/mnt/hdd2/docker/immich/postgres`;
- доступ: `http://IP:2283/`.

Ресурсы, бэкап и ограничения — в **[PHOTOS.md](PHOTOS.md)**. Если 8 ГБ RAM и нужен только базовый просмотр, ML-контейнер можно не запускать.

> В `.env.immich` **не задавайте `IMMICH_HOST`**. Контейнеры Immich общаются между собой по Docker DNS (`database`, `redis`, `immich-machine-learning`); IP хоста в этой переменной ломает ML-контейнер с ошибкой `Cannot assign requested address`.

---

## Дизайн (Penpot, опционально)

Penpot — открытый аналог Figma. Отдельный compose-файл, основной стек не трогает.

```bash
cp .env.penpot.example .env.penpot
nano .env.penpot    # PENPOT_PUBLIC_URI, PENPOT_SECRET_KEY, пароль БД

sudo mkdir -p /mnt/hdd2/docker/penpot/postgres /mnt/hdd2/docker/penpot/assets
sudo chown 1000:1000 /mnt/hdd2/docker/penpot
sudo chown -R 1001:1001 /mnt/hdd2/docker/penpot/assets

make penpot-up
```

- доступ: `http://IP:24/design/` (через nginx основного стека, подпуть `/design/`);
- данные: `/mnt/hdd2/docker/penpot` (`postgres/`, `assets/`);
- `assets/` должен принадлежать UID 1001 (пользователь `penpot` внутри образов). Если импорт `.penpot` или загрузка файлов падает с `AccessDeniedException: /opt/data/assets/...`, выполните `sudo chown -R 1001:1001 /mnt/hdd2/docker/penpot/assets`;
- вход: собственный аккаунт Penpot. Первый пользователь регистрируется сам; после создания аккаунтов добавьте в `PENPOT_FLAGS` флаг `disable-registration`, чтобы закрыть регистрацию;
- SMTP не нужен (`disable-email-verification`, письма и токены приглашений пишутся в логи);
- каталог Google Fonts и раздел **Libraries & templates** включены: шрифты отдаются через зеркало Bunny Fonts, шаблоны/библиотеки — с GitHub (`raw.githubusercontent.com`). Серверу нужен доступ в интернет к `fonts.bunny.net` и `raw.githubusercontent.com`, клиентам — только к Penpot. Для полностью офлайн-режима верните в `PENPOT_FLAGS` флаги `enable-air-gapped-conf` и `disable-google-fonts-provider` (останется только встроенный Source Sans Pro, раздел шаблонов скроется);
- стек: 5 контейнеров (`frontend`, `backend`, `exporter`, PostgreSQL, Valkey), ориентировочно 1,5–3 ГБ RAM;
- версия Penpot 2.20.0+ (поддержка подпути `/design/` появилась во frontend 2.20);
- Admin Console отключён (`disable-admin-console`): он требует путь `/admin-console/` у корня хоста. Если он нужен, Penpot придётся вынести на отдельный домен/порт с корнем `/`;
- `penpot-frontend` подключён к сети основного стека (`HOMELIB_NETWORK`, по умолчанию `auto-homelib_homelib-net`). Если каталог на сервере назван иначе, укажите фактическое имя сети в `.env.penpot`.

Если `git pull` падает с `Permission denied` на `nginx/conf.d/penpot.conf`, значит каталог остался root-овым после установки Control Plane/Converter: `sudo chown -R $USER:$USER nginx/conf.d`.

Первый старт занимает пару минут (миграции БД). Логи: `make penpot-logs`.

Бэкап:

```bash
docker exec homelib-penpot-postgres pg_dump -U penpot penpot > ~/penpot-$(date +%Y%m%d).sql
sudo tar -czf ~/penpot-assets-$(date +%Y%m%d).tar.gz -C /mnt/hdd2/docker/penpot assets
```

---

## Игровые серверы (ASKA)

Опциональный выделенный сервер ASKA в Docker (Alpine + Wine, образ `jimbit0/aska-dedicated-server`,
потому что сервер игры существует только под Windows). Отдельный compose-файл, на основной стек не влияет.

```bash
cp .env.aska.example .env.aska   # вставить Steam GSLT для App ID 1898300
make aska-up
```

Данные: `/mnt/hdd2/docker/aska` (`server/`, `saves/`, `bepinex/`), порты 27015/27016 UDP.
Подробности, моды BepInEx и бэкапы — [ASKA.md](ASKA.md).

### Игровой режим

Пока игровой сервер поднят, остальные контейнеры гасятся автоматически — остаются
только дашборд (`homelib-nginx`) и socket-proxy панели. Когда сервер остановлен,
всё возвращается. Ставится один раз:

```bash
make game-mode     # systemd-watcher, автозапуск
make game-status   # режим и список остановленного
```

Пока игровой сервер запущен, на дашборде появляется карточка с его именем,
адресом и числом игроков (Steam A2S через hardware-api); когда сервер остановлен —
карточка исчезает.

Подробности и тонкости — [GAME-MODE.md](GAME-MODE.md).

## 3D-принтер

На дашборде есть карточка **3D Printer** с живым статусом через Moonraker:

- состояние: печать / пауза / ожидание / готово / ошибка / offline;
- прогресс и примерное оставшееся время;
- имя файла;
- температуры стола и хотэнда;
- вентилятор и Z;
- кнопки **Пауза / Продолжить** и **Отмена** (с подтверждением);
- ссылка на Fluidd.

Проксирование Moonraker:

```text
/api/printer/ -> http://192.168.1.88:7125/
```

Живой статус работает, когда принтер включён и Moonraker доступен. Если принтер offline, карточка показывает `OFFLINE`, кнопки блокируются.

---

## Темы дашборда

В шапке четыре кнопки:

1. **Keenetic** — тёмная тема в духе Keenetic/Netcraze.
2. **Mechanicus** — Warhammer 40k, Adeptus Mechanicus: тёмный фон, латунь, шестерни.
3. **Matrix** — чёрный терминал с зелёным неоном и сканлайнами.
4. **Imperial** — Imperial / Dark Side command interface: чёрный фон, красные акценты и тонкая техническая сетка.

Выбор сохраняется в `localStorage` (`homelab-theme`). На телефоне темы располагаются отдельной строкой, карточки перестраиваются в одну колонку.

---

## Безопасность

Проект рассчитан на **доверенную локальную сеть**, а не на публикацию в интернет.

- Внешний basic-auth nginx отключён.
- **FileBrowser** требует собственный вход (`admin / homelib2024` по умолчанию).
- У Calibre-Web, Navidrome и Trilium есть свои аккаунты приложений.
- Не публикуйте порт `24` напрямую в интернет без TLS и отдельного reverse-proxy.
- Пароли в `.env`, `.env.immich` и `.env.penpot` не коммитьте.
- Control Plane требует отдельный пароль и работает через socket-proxy.
- Установка приложений по умолчанию выключена (`CONTROL_PLANE_ALLOW_INSTALL=false`).
- Импортированные контейнеры доступны только в read-only.
- Смените дефолтные пароли после первого запуска.

Очистка секретов из Git (если репозиторий был с runtime-данными):

```bash
git rm -r --cached navidrome/data
git rm --cached .env
git commit -m "Remove runtime data and local secrets from Git"
```

Удаление из текущего коммита не стирает историю; при необходимости используйте `git filter-repo`.

---

## Диагностика

```bash
# Контейнеры и порты
docker compose ps
sudo ss -tlnp | grep -E ':(24|8082|8083|8084|8085|8087|8089|8090|61208)'

# Сервисы
curl -s http://localhost:24/healthz
curl -s http://localhost:24/maps/health
curl -s http://localhost:8089/api/hardware

# Логи
docker logs homelib-nginx --tail 50
docker logs homelib-tileserver --tail 50
sudo journalctl -u hardware-api -n 30
sudo journalctl -u homelib.service -n 50
```

| Симптом | Что проверить |
|---|---|
| Дашборд не открывается | `docker compose ps`; контейнер `homelib-nginx`; порт 24 |
| FileBrowser просит вход | Это нормально; логин/пароль в `.env` или UI |
| Карта пустая | `bash scripts/maps-doctor.sh`; логи TileServer |
| GPU/диски на дашборде `—` | `make hardware-api`; `nvidia-smi`; `curl :8089/api/hardware` |
| Автозапуск не сработал | `systemctl status homelib.service`; `mountpoint /mnt/hdd1 /mnt/hdd2` |
| Нет места | `docker system prune -af`; старые логи; размер ZIM/карт |
| Permission denied на HDD | `make fix-perms`; UID/GID 1000 |
| 502 от nginx | Контейнер-источник не запущен или не в сети |
| `/design/` не открывается | `make penpot-status`; `docker logs homelib-penpot-frontend --tail 50`; имя сети в `.env.penpot` |
| `/apps/` не открывается | `systemctl status homelab-control-plane`; `curl :8095/healthz` |
| Control Plane не видит Docker | `docker ps`; socket-proxy на `:2375`; `DOCKER_HOST` в env |
| Не устанавливается приложение | `CONTROL_PLANE_ALLOW_INSTALL`; образ загружен; порт свободен |

---

## Структура проекта

```text
auto-homelib/
├── docker-compose.yml          # основной стек
├── docker-compose.photos.yml   # опциональный Immich
├── docker-compose.penpot.yml   # опциональный Penpot
├── .env.example                # локальные переменные
├── .env.penpot.example         # Penpot (опционально)
├── LICENSE                     # MIT
├── README.md
├── MAPS.md                     # карты
├── PHOTOS.md                   # Immich
├── NEXT_STEPS.md               # чек-лист
├── Makefile
├── control-plane/              # FastAPI-панель, каталог, deploy
├── converter/                  # документы и изображения
│   ├── backend/
│   ├── catalog/
│   ├── deploy/
│   ├── docs/
│   └── scripts/
├── nginx/
│   ├── nginx.conf
│   ├── dashboard.html
│   ├── map.html                # полноэкранная карта
│   ├── conf.d/                 # Penpot + генерируемые snippets
│   └── libs/                   # MapLibre локально
├── tileserver/
│   ├── config.json
│   └── styles/northwestern/style.json
├── scripts/
│   ├── maps-doctor.sh
│   ├── hardware-api.py
│   ├── hardware-api.service
│   ├── homelib.service
│   ├── docker-homelib-mounts.conf
│   └── ...
└── navidrome/                  # runtime-данные, не коммитить
```

---

## Лицензия

Код проекта распространяется по лицензии **MIT** — см. [LICENSE](LICENSE).

Данные имеют собственные лицензии:

- OpenStreetMap / карты — © OpenStreetMap contributors, ODbL;
- Protomaps — BSD-3-Clause;
- книги, ZIM, музыка — лицензии источников;
- стиль карты — производная от `tileserver-gl-styles` (MapTiler, BSD-2-Clause), атрибуция OSM обязательна.

---

## Changelog

- **v4.2** — опциональный Penpot: дизайн-инструмент (аналог Figma) в `/design/`, карточка и статус на дашборде
- **v4.1** — Converter MVP: документы и изображения, очередь, TTL, отдельный пароль
- **v4.0** — Control Plane: каталог приложений, установка, автозагрузка, обновления с откатом, импорт и SSE-логи
- **v3.10** — карта: POI, номера домов, полноэкранный режим, deep zoom; live-статус 3D-принтера; Immich-статус; частота CPU
- **v3.9** — README переписан, добавлена лицензия MIT
- **v3.8** — блок «Хранилище» в центральной колонке дашборда
- **v3.7** — карточка 3D-принтера (Fluidd)
- **v3.6** — Ollama и Open WebUI убраны из стека
- **v3.5** — автозапуск стека и защита от старта без HDD
- **v3.4** — тёмная Keenetic, мониторинг CPU/GPU/RAM/дисков
- **v3.1–v3.3** — карты, темы, адаптивка, исправление nginx
- **v3.0** — переход на Ubuntu Server и Docker Compose
- **v1.0–v2.0** — первые версии: Nginx, Kiwix, Calibre-Web, FileBrowser, Trilium, CyberChef, Glances

---

**Автор:** [@ignatyevnik](https://github.com/ignatyevnik)<br>
**Обновлено:** декабрь 2026<br>
**Версия:** v4.2
