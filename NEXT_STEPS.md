# ✅ Что сделано и что осталось сделать

Короткая шпаргалка, чтобы не потерять контекст. Подробности — в [README.md](README.md) и [MAPS.md](MAPS.md).

## Уже сделано в репозитории

- [x] Оффлайн-карты: `config.json` и стиль монтируются в `/config`, архивы остаются на HDD2 (`/mnt/hdd2/docker/{maps,pmtiles}`).
- [x] Порт TileServer исправлен на `8085`.
- [x] nginx проксирует `/maps/`, `/data/`, `/fonts/`, `/styles/`; добавлены gzip, кеш статики и `/healthz`.
- [x] Рабочий векторный стиль без интернета; шрифты `Noto Sans Regular` берутся из образа.
- [x] Дашборд: относительные URL, нормальный resize карты, статус загрузки.
- [x] Три темы дашборда: **Keenetic**, **Mechanicus**, **Matrix**; выбор сохраняется в браузере.
- [x] Адаптивка для телефона: перенос шапки, нормальные шрифты, кнопки под палец, сетка в одну колонку.
- [x] Внешний basic-auth убран; пароль остался только у FileBrowser.
- [x] Kanboard удалён из compose/дашборда; данные на диске не тронуты.
- [x] Ротация логов Docker, healthcheck nginx.
- [x] Удалены дубликаты MapLibre, `.bak/.old`, `nginx-pmtiles`, plaintext-пароль.
- [x] `MAPS.md`, `scripts/maps-doctor.sh`, `.env.example`, `.gitignore`.

## Что сделать на сервере

1. Забрать изменения из Git.
2. Остановить Kanboard и сохранить его данные:
   ```bash
   docker stop homelib-kanboard 2>/dev/null || true
   sudo tar -czf ~/kanboard-backup-$(date +%Y%m%d).tar.gz -C /mnt/hdd2/docker kanboard
   ```
3. Если в `/mnt/hdd2/docker/maps` были свои `config.json`/`styles` — перенести нужные правки в `./tileserver/` (старые файлы не удаляются).
4. Поднять стек:
   ```bash
   docker compose up -d --remove-orphans
   docker compose restart tileserver nginx
   ```
5. Положить карту в `/mnt/hdd2/docker/pmtiles/northwestern.mbtiles` (или PMTiles и поправить `config.json`).
6. Проверить:
   ```bash
   docker compose config >/dev/null
   docker exec homelib-nginx nginx -t
   bash scripts/maps-doctor.sh
   ```
7. Открыть `http://IP:24/` и проверить три темы и телефон.

## Не делать

- Не запускать `docker compose down -v` и `docker volume prune -f`.
- Не удалять `/mnt/hdd2/docker/kanboard` до бэкапа.
- Не коммитить runtime-данные `navidrome/data` и `.env` (см. команды очистки в README).

## Опционально

- Убрать исторические runtime-данные из Git:
  ```bash
  git rm -r --cached navidrome/data
  git rm --cached .env
  git commit -m "Remove runtime data and local secrets from Git"
  ```
- Отключить собственные логины Calibre-Web/Navidrome/Trilium/Open WebUI в их настройках, если нужен полностью открытый доступ.
