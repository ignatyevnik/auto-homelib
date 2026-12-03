# 📷 Хранилище фотографий (опционально)

Можно, и для домашнего сервера самый практичный вариант — **Immich**. Он ближе всего к Google Photos: мобильное приложение с автозагрузкой, лица, поиск, альбомы, шаринг, просмотр видео.

В репозитории лежит отдельный стек [docker-compose.photos.yml](docker-compose.photos.yml). Он **не входит** в основной `docker-compose.yml` и не запускается вместе с ним — ничего не сломает, если не запускать.

## Что нужно понимать по ресурсам

| Компонент | Примерно |
|---|---|
| Immich server | 0.5–1 ГБ RAM |
| Postgres | 0.3–0.5 ГБ RAM |
| Redis | 50–100 МБ |
| Machine Learning | 0.5–1.5 ГБ RAM, на CPU медленно |
| Диск под оригиналы | зависит от библиотеки; 1000 фото ≈ 3–8 ГБ |

Сервер на i5-2380P и 8–16 ГБ RAM потянет Immich, если не грузить ML одновременно с другими тяжёлыми сервисами. На GTX 1050 Ti можно включить CUDA для ML, но для старта это не обязательно.

## Куда класть данные

Стек использует две точки:

- **Оригиналы:** `/mnt/hdd2/docker/photos` — большой каталог на HDD2, его нужно бэкапить.
- **База Postgres:** `/mnt/hdd2/docker/immich/postgres` — тоже на HDD2, но она меньше.

HDD2 выбран как более свободный диск. Держите бэкап на **другом** физическом диске (например, HDD1), а не рядом с оригиналами.

## Установка

```bash
cd ~/auto-homelib

# 1. Создать каталоги
sudo mkdir -p /mnt/hdd2/docker/photos /mnt/hdd2/docker/immich/postgres
sudo chown -R 1000:1000 /mnt/hdd2/docker/photos /mnt/hdd2/docker/immich

# 2. Настроить окружение
cp .env.immich.example .env.immich
nano .env.immich          # пароль DB_PASSWORD и пути

# 3. Запустить отдельный стек
docker compose --env-file .env.immich -f docker-compose.photos.yml up -d

# 4. Проверить
docker compose --env-file .env.immich -f docker-compose.photos.yml ps
curl -I http://127.0.0.1:2283/
```

Открыть: `http://IP:2283/`. Первый пользователь становится администратором.

После первого запуска контейнеры Immich имеют `restart: unless-stopped`. Если установлен `homelib.service` (`make boot-enable`), он при загрузке дополнительно делает `up -d` для этого стека, когда рядом есть `.env.immich`.

## Остановка и удаление

```bash
# Остановить, данные остаются
docker compose --env-file .env.immich -f docker-compose.photos.yml down

# Удалить контейнеры и том кеша ML (оригиналы и Postgres не удаляются)
docker compose --env-file .env.immich -f docker-compose.photos.yml down -v
```

`down -v` удалит только named volume кеша ML; каталоги `${UPLOAD_LOCATION}` и `${DB_DATA_LOCATION}` — bind-mount, они остаются.

## Бэкап

Минимум:

```bash
sudo mkdir -p /mnt/hdd1/backup

# Оригиналы — на другой диск
sudo tar -czf /mnt/hdd1/backup/photos-$(date +%Y%m%d).tar.gz \
  -C /mnt/hdd2/docker photos

# База Immich (логический дамп)
docker exec homelib-immich-postgres \
  pg_dump -U immich immich > /mnt/hdd1/backup/immich-$(date +%Y%m%d).sql
```

Лучше хранить бэкап на **другом** физическом диске, а не на том же HDD, где лежат оригиналы.

## Ограничения

- Нет автоматического проксирования через nginx: Immich открывается напрямую на `:2283`. Это проще и не ломает остальной стек.
- Если хочется `http://IP:24/photos/`, это отдельная настройка reverse-proxy. **Не задавайте `IMMICH_HOST` в `.env.immich`**: контейнеры должны общаться по Docker DNS, иначе ML-контейнер упадёт с `Cannot assign requested address`.
- Не запускайте Immich ML одновременно с другими тяжёлыми сервисами на 8 ГБ RAM.
- Фотографии — это данные, которые нельзя восстановить. Настройте бэкап **до** загрузки библиотеки.

## Что сказать мне, если хочешь, чтобы я добавил карточку в дашборд

После запуска Immich можно добавить карточку `Photos (:2283)` в дашборд и опциональный `location /photos/`. Но сначала убедимся, что прямой `:2283` работает.
