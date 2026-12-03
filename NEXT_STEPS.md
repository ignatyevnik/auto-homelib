# ✅ Что сделано и что осталось сделать

Короткая шпаргалка, чтобы не потерять контекст. Подробности — в [README.md](README.md), [MAPS.md](MAPS.md) и [PHOTOS.md](PHOTOS.md).

## Уже сделано в репозитории

- [x] Оффлайн-карты: `config.json` и стиль монтируются в `/config`, архивы остаются на HDD2 (`/mnt/hdd2/docker/{maps,pmtiles}`).
- [x] Порт TileServer исправлен на `8085`; nginx проксирует `/maps/`, `/data/`, `/fonts/`, `/styles/`.
- [x] Тёмная тема Keenetic, Mechanicus и Matrix; переключатель в шапке, выбор сохраняется.
- [x] Адаптивка для телефона: перенос шапки, нормальные шрифты и кнопки, сетка в одну колонку.
- [x] Мониторинг: CPU, GPU, RAM, LOAD, uptime и заполненность `/`, `/mnt/hdd1`, `/mnt/hdd2`.
- [x] `hardware-api` обновлён: GPU через `nvidia-smi` (загрузка, VRAM, температура) и диски.
- [x] Опциональный Immich для фотографий (`docker-compose.photos.yml`, не входит в основной стек).
- [x] Внешний basic-auth убран; пароль остался только у FileBrowser.
- [x] Kanboard удалён из compose/дашборда; данные на диске не тронуты.
- [x] Ротация логов Docker, healthcheck nginx, gzip, `MAPS.md`, `maps-doctor.sh`, `.env.example`.

## Что сделать на сервере

### 1. Обновить код и контейнеры

```bash
cd ~/auto-homelib
git pull origin main

docker stop homelib-kanboard 2>/dev/null || true
sudo tar -czf ~/kanboard-backup-$(date +%Y%m%d).tar.gz \
  -C /mnt/hdd2/docker kanboard

docker compose up -d --remove-orphans
docker compose restart tileserver nginx
```

### 1a. Включить автозапуск при загрузке

Сначала убедитесь, что HDD монтируются через `/etc/fstab` (иначе юнит специально не даст Docker создать пустые каталоги):

```bash
mountpoint /mnt/hdd1 && mountpoint /mnt/hdd2
make boot-enable
systemctl status homelib.service
```

Если репозиторий лежит не в `/home/malkavlib/auto-homelib`, поправьте `WorkingDirectory` в `/etc/systemd/system/homelib.service`.

### 2. Установить новый hardware-api (для GPU/дисков)

```bash
make hardware-api
# или вручную:
# sudo cp scripts/hardware-api.py /opt/homelab/hardware-api.py
# sudo cp scripts/hardware-api.service /etc/systemd/system/hardware-api.service
# sudo systemctl daemon-reload && sudo systemctl restart hardware-api

curl -s http://localhost:8089/api/hardware | head -c 500
```

Если сервис уже был установлен — файл всё равно нужно заменить, старый API не отдаёт загрузку GPU и диски.

### 3. Проверить мониторинг

```bash
curl -s http://localhost:24/api/glances/cpu
curl -s http://localhost:24/api/glances/fs
curl -s http://localhost:24/api/glances/gpu
curl -s http://localhost:8089/api/hardware
```

Открыть дашборд и проверить: CPU/GPU/RAM, три диска, температуру. Если GPU `—`, проверьте `nvidia-smi` на хосте и что сервис hardware-api перезапущен.

### 4. Карты

```bash
bash scripts/maps-doctor.sh
```

Файл карты — `/mnt/hdd2/docker/pmtiles/northwestern.mbtiles` (или PMTiles + правка `tileserver/config.json`).

### 5. Фотографии (опционально)

```bash
cp .env.immich.example .env.immich
nano .env.immich        # пароль БД и пути

sudo mkdir -p /mnt/hdd1/docker/photos /mnt/hdd2/docker/immich/postgres
sudo chown -R 1000:1000 /mnt/hdd1/docker/photos /mnt/hdd2/docker/immich

make photos-up
curl -I http://127.0.0.1:2283/
```

Подробности и бэкап — в [PHOTOS.md](PHOTOS.md).

## Не делать

- Не запускать `docker compose down -v` и `docker volume prune -f`.
- Не удалять `/mnt/hdd2/docker/kanboard` до бэкапа.
- Не коммитить `.env`, `.env.immich`, `navidrome/data` и фотографии.
