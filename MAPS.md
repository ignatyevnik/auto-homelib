# 🗺️ Оффлайн-карты: почему не работало и как доделать

Документ описывает текущую схему карт в `auto-homelib`, конкретные причины прошлой неудачи и два рабочих пути: **MBTiles** (то, что уже почти собрано) и **PMTiles** (проще для больших регионов).

---

## 1. Как карты устроены сейчас

```
Браузер
  │  http://192.168.1.38:24/            (дашборд)
  │  http://192.168.1.38:24/maps/...    (TileServer-GL через nginx)
  ▼
nginx :24  ──/maps/──►  tileserver-gl :8080 (в контейнере), снаружи :8085
           ──/data/──►  TileJSON и тайлы
           ──/fonts/──► глифы (подписи)
           ──/styles/──► стили
           ──/pmtiles/──► статические .pmtiles (необязательно)
```

Ключевые файлы и каталоги:

| Что | Где на хосте | Где в контейнере |
|---|---|---|
| Конфиг TileServer | `./tileserver/config.json` | `/config/config.json` |
| Стиль карты | `./tileserver/styles/northwestern/style.json` | `/config/styles/northwestern/style.json` |
| Архивы карт (MBTiles/PMTiles) | `/mnt/hdd2/docker/pmtiles/` (HDD2) | `/data/mbtiles` |
| Прочие файлы карт | `/mnt/hdd2/docker/maps/` (HDD2) | `/data` |
| Шрифты | встроены в образ (`tileserver-gl-styles`) | `/usr/src/app/node_modules/tileserver-gl-styles/fonts` |

TileServer-GL сам переписывает ссылки стиля на `local://data/...` и `local://fonts/...`, поэтому nginx проксирует не только `/maps/`, но и корневые `/data/`, `/fonts/`, `/styles/`.

Проверить всё одной командой:

```bash
bash scripts/maps-doctor.sh
```

---

## 2. Почему в прошлый раз не получилось

Это не одна ошибка, а несколько наложившихся:

1. **`config.json` не попадал в контейнер.** В `docker-compose.yml` монтировались только каталоги `maps` и `pmtiles`, а `./tileserver/config.json` — нет. TileServer-GL искал `config.json` в `/data`, не находил и запускался в автоматическом режиме. В автоматическом режиме он сканирует только текущий каталог `/data`, а `.mbtiles` лежал в `/data/mbtiles/`, то есть во вложенном каталоге. Итог: стилей нет, данные не найдены, при наличии интернета скачивался демо-файл Zurich.
2. **Не было файла стиля.** В репозитории отсутствовал `style.json`, поэтому запрос `/maps/styles/northwestern/style.json` возвращал 404. MapLibre показывает в этом случае пустое серое поле без внятной ошибки.
3. **Порт не совпадал.** В `docker-compose.yml` было `8086:8080`, а в README, дашборде и проверках — `8085`. Прямая ссылка из дашборда вела на несуществующий порт.
4. **URL был захардкожен.** Стиль запрашивался как `http://192.168.1.38:24/...`, при этом title и README использовали `192.168.1.38`. При смене IP или заходе по hostname карта ломалась.
5. **MapLibre просил `/data/...` и `/fonts/...`, а nginx проксировал только `/maps/`.** После загрузки стиля браузер запрашивает TileJSON `/data/northwestern.json` и глифы `/fonts/...` с порта 24. Этих location в nginx не было — 404, карта пустая даже при живом TileServer.
6. **Битый `/libs/`.** В compose каталог `./nginx/libs` монтировался в `/etc/nginx/html/libs`, а nginx отдавал `/usr/share/nginx/html/libs/`. Файлы MapLibre лежали в двух копиях, и одна из них была недоступна.
7. **PMTiles-конфиг был мёртвым.** `nginx-pmtiles/default.conf` лежал в репозитории, но сервиса, монтирования и данных для него не было. При этом TileServer-GL версии 5 **умеет PMTiles сам** — отдельный nginx не нужен.

---

## 3. Быстрая диагностика

```bash
# 1. Контейнеры
docker compose ps
docker logs homelib-tileserver --tail 50

# 2. Что видит TileServer
curl -s http://127.0.0.1:24/maps/styles.json
curl -sI http://127.0.0.1:24/maps/styles/northwestern/style.json
curl -s http://127.0.0.1:24/data/northwestern.json

# 3. Файлы
ls -lh /mnt/hdd2/docker/pmtiles/
ls -lh tileserver/styles/northwestern/

# 4. Формат MBTiles
head -c 16 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles | xxd
# должно быть: 5351 4c69 7465 2066 6f72 6d61 7420 3300  (SQLite format 3)
```

Если `docker logs homelib-tileserver` содержит:

- `Serving raw data only...` — у данных нет стиля или имя/формат не OpenMapTiles; нужен свой `style.json`;
- `Downloading sample data` — TileServer не нашёл ваш файл и полез в интернет; проверьте путь и `config.json`;
- `ERROR: style ... missing data source` — в стиле указан не тот id, что в `config.data`;
- `The specified path for "..." does not exist` — в контейнере нет каталога из `options.paths`; проверьте монтирование.

---

## 4. Вариант A: MBTiles (текущая схема)

### 4.1. Положить файл

```bash
mkdir -p /mnt/hdd2/docker/pmtiles
sudo mv northwestern.mbtiles /mnt/hdd2/docker/pmtiles/
sudo chown 1000:1000 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles
```

Имя файла должно совпадать с `config.data.northwestern.mbtiles` в [`tileserver/config.json`](tileserver/config.json), либо поправьте конфиг.

### 4.2. Проверить схему данных

```bash
sqlite3 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles \
  "select name, value from metadata where name in ('name','format','description');"
```

- `format = pbf` — векторные тайлы, нужен векторный стиль;
- `format = png/jpg/webp` — растровые тайлы, подойдёт растровый стиль (см. п. 4.5).

### 4.3. Стиль

В репозитории уже лежит [`tileserver/styles/northwestern/style.json`](tileserver/styles/northwestern/style.json) — тёмный стиль под схему OpenMapTiles / `tilemaker`. Он специально терпим к неполной схеме: отсутствующие слои просто не рисуются.

Что добавлено в стиль:

- **POI** — цветные точки по категориям (еда, здоровье, транспорт, магазины, культура) и подписи;
- **номера домов** из слоя `housenumber` — появляются с zoom 16;
- **номера дорог** из `transportation_name.ref`;
- подписи водоёмов, аэродромов и горных вершин;
- подписи городов/посёлков и улиц.

Иконки-спрайты не используются: вместо них цветные точки, чтобы не тянуть внешние ассеты. Если нужны настоящие иконки POI, потребуется локальный sprite-набор.

Если ваши тайлы собраны `tilemaker` с примером конфигурации, стиль подойдёт почти без изменений. Если используется другой набор слоёв — посмотрите, какие слои реально есть:

```bash
sqlite3 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles \
  "select json_extract(value, '$.vector_layers') from metadata where name='json';" | head -c 2000
```

и поправьте `source-layer` в стиле.

### 4.4. Собрать MBTiles из OSM PBF (если файла ещё нет)

`tilemaker` требует `config.json` и `process.lua`. Пример из репозитория tilemaker как раз соответствует нашему стилю.

```bash
cd /mnt/hdd2/docker/pmtiles

# 1. Скачать PBF (пример: Северо-Западный федеральный округ)
wget -c https://download.geofabrik.de/russia/northwestern-fed-district-latest.osm.pbf

# 2. Взять пример конфигурации tilemaker
wget -O config.json https://raw.githubusercontent.com/systemed/tilemaker/master/resources/config-example.json
wget -O process.lua  https://raw.githubusercontent.com/systemed/tilemaker/master/resources/process-example.lua

# 3. Собрать MBTiles (нужно 2–4 ГБ RAM и 30–60 минут)
docker run --rm -it \
  -v /mnt/hdd2/docker/pmtiles:/data \
  ghcr.io/systemed/tilemaker:master \
  --input /data/northwestern-fed-district-latest.osm.pbf \
  --output /data/northwestern.mbtiles \
  --config /data/config.json \
  --process /data/process.lua

sudo chown 1000:1000 /mnt/hdd2/docker/pmtiles/northwestern.mbtiles
```

> В старом README команда запускалась без `--config` и `--process` — tilemaker в таком случае ищет файлы в текущем каталоге и падает, если их нет. Это ещё одна причина «не получилось».

### 4.5. Если тайлы растровые

Замените стиль на минимальный растровый (`tileserver/styles/northwestern/style.json`):

```json
{
  "version": 8,
  "name": "Raster offline",
  "sources": {
    "raster": {
      "type": "raster",
      "url": "mbtiles://{northwestern}",
      "tileSize": 256
    }
  },
  "layers": [
    { "id": "raster", "type": "raster", "source": "raster" }
  ]
}
```

### 4.6. Перезапуск и проверка

```bash
docker compose up -d tileserver nginx
docker compose restart tileserver
docker logs homelib-tileserver --tail 30

curl -sI http://127.0.0.1:24/maps/styles/northwestern/style.json   # 200
curl -s  http://127.0.0.1:24/data/northwestern.json | head -c 300  # TileJSON
```

Откройте дашборд — в карте должен появиться статус `КАРТА: OK`.

---

## 5. Вариант B: PMTiles (рекомендуется для больших регионов)

TileServer-GL 5 умеет PMTiles нативно. Один файл, без отдельного nginx и без базы SQLite.

### 5.1. Положить файл

```bash
ls -lh /mnt/hdd2/docker/pmtiles/*.pmtiles
head -c 7 /mnt/hdd2/docker/pmtiles/northwestern.pmtiles   # PMTiles
```

Посмотреть метаданные и схему слоёв без внешних утилит:

```bash
python3 scripts/pmtiles-info.py /mnt/hdd2/docker/pmtiles/northwestern.pmtiles
```

Скрипт показывает `tile_type`, зум, `vector_layers` и предполагаемый стиль. Если файл на самом деле SQLite/MBTiles с расширением `.pmtiles`, он честно скажет об этом.

### 5.2. Переключить конфиг

В [`tileserver/config.json`](tileserver/config.json) замените блок `data`:

```json
"data": {
  "northwestern": {
    "pmtiles": "northwestern.pmtiles"
  }
}
```

Стиль можно не менять: `mbtiles://{northwestern}` и `pmtiles://{northwestern}` в TileServer-GL ссылаются на **id из config.data**, а тип файла определяется по конфигу. Но логичнее поставить в стиле:

```json
"url": "pmtiles://{northwestern}"
```

Перезапуск:

```bash
docker compose restart tileserver
docker logs homelib-tileserver --tail 30
curl -s http://127.0.0.1:24/maps/styles.json
```

### 5.3. Если PMTiles собран из OpenMapTiles

Наш стиль подойдёт. Если это Protomaps Basemap (другая схема слоёв), нужен стиль Protomaps: его генерируют пакетом `@protomaps/basemaps` и кладут в `tileserver/styles/<id>/style.json`. Готовый универсальный стиль туда не подставляется — слои не совпадут.

Проверка схемы:

```bash
python3 scripts/pmtiles-info.py /mnt/hdd2/docker/pmtiles/ВАШ_ФАЙЛ.pmtiles
```

- `vector layers` содержат `water`, `transportation`, `building`, `place` → схема OpenMapTiles/tilemaker, текущий стиль подходит.
- содержат `earth`, `roads`, `places`, `pois` → Protomaps Basemap, нужен Protomaps-стиль.
- `tile type` = `png/jpeg/webp/avif` → растровые тайлы, нужен растровый стиль.

### 5.4. Статическая раздача PMTiles (без TileServer)

Необязательный путь: nginx уже умеет отдавать `/pmtiles/*.pmtiles` с Range и CORS. Но MapLibre не понимает формат сам — нужен браузерный `pmtiles.js` и регистрация протокола:

```html
<script src="/libs/pmtiles/pmtiles.js"></script>
<script>
  const protocol = new pmtiles.Protocol();
  maplibregl.addProtocol('pmtiles', protocol.tile);
  const map = new maplibregl.Map({
    container: 'map',
    style: '/maps/styles/northwestern/style.json' // source: pmtiles:///pmtiles/northwestern.pmtiles
  });
</script>
```

Проверка Range:

```bash
curl -sI -H 'Range: bytes=0-15' http://127.0.0.1:24/pmtiles/northwestern.pmtiles
# 206 Partial Content + Accept-Ranges: bytes
```

Для дашборда этот путь не нужен: TileServer-GL сам отдаёт PMTiles.

---

## 6. Шрифты и подписи

Стиль ссылается на `Noto Sans Regular`. Конфиг указывает на шрифты, встроенные в образ:

```json
"fonts": "/usr/src/app/node_modules/tileserver-gl-styles/fonts"
```

Скачивать шрифты не нужно. Если вы замените стиль на шрифт, которого нет (например, `Open Sans Regular`), подписи пропадут, а в логах будет `Font not found`. Тогда либо используйте `Noto Sans Regular`, либо положите нужный шрифт в `/mnt/hdd2/docker/maps/fonts/<Имя>/<диапазон>.pbf` и укажите:

```json
"fonts": "fonts"
```

Оффлайн-наборы глифов: <https://fonts.openmaptiles.org/> (например, `Noto Sans Regular`).

---

## 7. Частые симптомы

| Симптом | Причина | Что проверить |
|---|---|---|
| Пустая серая карта, в консоли 404 на `style.json` | стиль не найден | `curl /maps/styles.json`, имя стиля в `config.styles` |
| Стиль 200, но карта пустая | `/data/...` или `/fonts/...` 404 | `curl /data/northwestern.json`, логи tileserver |
| `Serving raw data only` | нет стиля или имя MBTiles не содержит `openmaptiles` | свой `style.json` + `config.styles` |
| `Downloading sample data` | TileServer не нашёл файл | файл в `/data/mbtiles/`, имя совпадает с конфигом |
| Контейнер tileserver перезапускается | нет каталога из `options.paths` или битый JSON | `docker logs`, `json.tool` |
| Нет подписей | 404 на `/fonts/...` | путь `fonts`, `Noto Sans Regular` |
| Прямая ссылка `:8085` не открывается | порт 8086 в compose | `docker compose ps`, `ss -tln` |
| `//` в config.json | JSON не поддерживает комментарии | `python3 -m json.tool tileserver/config.json` |

---

## 8. Полезные команды

```bash
# Перезапуск только карт
docker compose up -d tileserver nginx
docker compose restart tileserver

# Логи
docker logs homelib-tileserver --tail 100 -f

# Проверка конфига nginx
docker exec homelib-nginx nginx -t && docker exec homelib-nginx nginx -s reload

# Полная диагностика карт
bash scripts/maps-doctor.sh
```

> Внешней авторизации у карт нет: nginx отдаёт `/maps/`, `/data/`, `/fonts/` и `/styles/` без пароля. Пароль остался только у FileBrowser.

---

## 9. Лицензии данных

- OpenStreetMap: © OpenStreetMap contributors, ODbL.
- Protomaps: данные OSM, стили — BSD-3-Clause.
- Стиль в этом репозитории — упрощённая производная от `tileserver-gl-styles` (MapTiler, BSD-2-Clause); атрибуция OSM обязательна.

При публикации карт наружу сохраняйте строку атрибуции в стиле (`metadata.attribution`).
