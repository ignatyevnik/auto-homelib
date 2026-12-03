#!/usr/bin/env bash
# ============================================================================
# maps-doctor.sh — диагностика оффлайн-карт auto-homelib
#
# Запуск на сервере из корня репозитория:
#   bash scripts/maps-doctor.sh
#
# Ничего не меняет. Проверяет файлы, конфиг, контейнеры и HTTP-маршруты,
# затем печатает список проблем и подсказки.
# ============================================================================

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Можно переопределить переменными окружения:
#   MAPS_DIR=/mnt/hdd2/docker/maps DATA_DIR=/mnt/hdd2/docker/pmtiles ./scripts/maps-doctor.sh
MAPS_DIR="${MAPS_DIR:-/mnt/hdd2/docker/maps}"
DATA_DIR="${DATA_DIR:-/mnt/hdd2/docker/pmtiles}"
CONFIG_FILE="${CONFIG_FILE:-$REPO_DIR/tileserver/config.json}"
STYLE_FILE="${STYLE_FILE:-$REPO_DIR/tileserver/styles/northwestern/style.json}"

if [ -f "$REPO_DIR/.env" ]; then
    # shellcheck disable=SC1091
    . "$REPO_DIR/.env" 2>/dev/null || true
fi
SERVER_IP="${SERVER_IP:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
WEB_PORT="${WEB_PORT:-${SERVER_PORT:-24}}"
TILES_PORT="${TILES_PORT:-8085}"
BASE="http://127.0.0.1:${WEB_PORT}"

FAIL=0
WARN=0

section() { printf '\n=== %s ===\n' "$*"; }
ok()      { printf '  [ OK ]   %s\n' "$*"; }
warn()    { printf '  [ WARN ] %s\n' "$*"; WARN=$((WARN + 1)); }
fail()    { printf '  [ FAIL ] %s\n' "$*"; FAIL=$((FAIL + 1)); }
info()    { printf '           %s\n' "$*"; }

http_code() {
    if command -v curl >/dev/null 2>&1; then
        curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$1" 2>/dev/null || echo '000'
    else
        echo 'no-curl'
    fi
}

check_json() {
    local file="$1"
    if command -v python3 >/dev/null 2>&1; then
        python3 -m json.tool "$file" >/dev/null 2>&1
    elif command -v jq >/dev/null 2>&1; then
        jq empty "$file" >/dev/null 2>&1
    else
        return 0
    fi
}

printf 'auto-homelib maps doctor\n'
printf 'repo:    %s\n' "$REPO_DIR"
printf 'maps:    %s\n' "$MAPS_DIR"
printf 'data:    %s\n' "$DATA_DIR"
printf 'web:     %s\n' "$BASE"

# ---------------------------------------------------------------------------
section '1. Файлы конфигурации'
# ---------------------------------------------------------------------------
if [ -f "$CONFIG_FILE" ]; then
    if check_json "$CONFIG_FILE"; then
        ok "config.json существует и является валидным JSON"
    else
        fail "config.json — невалидный JSON (уберите комментарии // и висячие запятые)"
    fi
else
    fail "нет $CONFIG_FILE"
fi

if [ -f "$STYLE_FILE" ]; then
    if check_json "$STYLE_FILE"; then
        ok "style.json существует и является валидным JSON"
    else
        fail "style.json — невалидный JSON"
    fi
else
    fail "нет $STYLE_FILE"
fi

if [ -d "$MAPS_DIR" ]; then
    ok "каталог стилей существует: $MAPS_DIR"
else
    fail "нет каталога $MAPS_DIR (создайте: sudo mkdir -p $MAPS_DIR/{styles,fonts})"
fi

if [ -d "$DATA_DIR" ]; then
    ok "каталог архивов существует: $DATA_DIR"
else
    fail "нет каталога $DATA_DIR (создайте: sudo mkdir -p $DATA_DIR)"
fi

# ---------------------------------------------------------------------------
section '2. Архивы карт'
# ---------------------------------------------------------------------------
shopt -s nullglob
MBTILES=("$DATA_DIR"/*.mbtiles)
PMTILES=("$DATA_DIR"/*.pmtiles)
STRAY_MBTILES=("$MAPS_DIR"/*.mbtiles)
shopt -u nullglob

if [ "${#MBTILES[@]}" -eq 0 ] && [ "${#PMTILES[@]}" -eq 0 ]; then
    fail "в $DATA_DIR нет ни .mbtiles, ни .pmtiles"
else
    for f in "${MBTILES[@]}"; do
        ok "MBTiles: $(basename "$f") ($(du -h "$f" | cut -f1))"

        header="$(head -c 16 "$f" 2>/dev/null | tr -d '\000')"
        case "$header" in
            "SQLite format 3") ok "  заголовок SQLite корректен" ;;
            *) fail "  это не SQLite/MBTiles (заголовок: $(printf '%s' "$header" | tr -cd '[:print:]'))" ;;
        esac

        if command -v sqlite3 >/dev/null 2>&1; then
            name="$(sqlite3 "$f" "select value from metadata where name='name';" 2>/dev/null)"
            format="$(sqlite3 "$f" "select value from metadata where name='format';" 2>/dev/null)"
            [ -n "$name" ]   && info "metadata.name:   ${name:-—}"
            [ -n "$format" ] && info "metadata.format: ${format:-—}"
            case "$format" in
                pbf) ok "  векторные тайлы (pbf): нужен векторный стиль" ;;
                png|jpg|jpeg|webp) ok "  растровые тайлы ($format): подойдёт растровый стиль" ;;
                "") warn "  metadata.format пуст — проверьте файл" ;;
                *) warn "  необычный формат: $format" ;;
            esac
        else
            info "  sqlite3 не установлен — metadata не проверена (sudo apt install sqlite3)"
        fi
    done

    for f in "${PMTILES[@]}"; do
        ok "PMTiles: $(basename "$f") ($(du -h "$f" | cut -f1))"
        magic="$(head -c 7 "$f" 2>/dev/null)"
        if [ "$magic" = "PMTiles" ]; then
            ok "  сигнатура PMTiles корректна"
        else
            fail "  это не PMTiles (сигнатура: $(printf '%s' "$magic" | tr -cd '[:print:]'))"
        fi
    done
fi

if [ "${#STRAY_MBTILES[@]}" -gt 0 ]; then
    warn "MBTiles лежит в $MAPS_DIR; config.json ищет их в $DATA_DIR"
    info "перенесите: sudo mv \"$MAPS_DIR\"/*.mbtiles \"$DATA_DIR\"/"
fi

# Сверяем запись в config.data с файлами.
if [ -f "$CONFIG_FILE" ] && check_json "$CONFIG_FILE"; then
    data_line=""
    if command -v python3 >/dev/null 2>&1; then
        data_line="$(python3 - "$CONFIG_FILE" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    config = json.load(handle)

for key, value in (config.get("data") or {}).items():
    if isinstance(value, dict) and "mbtiles" in value:
        print(f"mbtiles\t{value['mbtiles']}")
        break
    if isinstance(value, dict) and "pmtiles" in value:
        print(f"pmtiles\t{value['pmtiles']}")
        break
PY
)"
    fi

    if [ -n "$data_line" ]; then
        data_type="${data_line%%$'\t'*}"
        data_name="${data_line#*$'\t'}"
        if [ -f "$DATA_DIR/$data_name" ]; then
            ok "config.data ссылается на существующий файл ($data_type): $data_name"
        else
            fail "config.data ссылается на $data_type '$data_name', но файла нет в $DATA_DIR"
        fi
    else
        warn "не удалось прочитать блок data из config.json"
    fi
fi

# ---------------------------------------------------------------------------
section '3. Контейнеры'
# ---------------------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
    fail "docker не найден в PATH"
else
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'homelib-tileserver'; then
        ok "контейнер homelib-tileserver запущен"
    else
        fail "контейнер homelib-tileserver не запущен (docker compose up -d tileserver)"
    fi

    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'homelib-nginx'; then
        ok "контейнер homelib-nginx запущен"
    else
        fail "контейнер homelib-nginx не запущен (docker compose up -d nginx)"
    fi

    if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'homelib-nginx'; then
        if docker exec homelib-nginx nginx -t >/dev/null 2>&1; then
            ok "nginx -t: конфигурация валидна"
        else
            fail "nginx -t: ошибка конфигурации (docker exec homelib-nginx nginx -t)"
        fi
    fi

    if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'homelib-tileserver'; then
        log="$(docker logs homelib-tileserver --tail 80 2>&1)"
        printf '%s\n' "$log" | grep -qi 'Serving raw data only' \
            && warn "логи: 'Serving raw data only' — у данных нет подходящего стиля"
        printf '%s\n' "$log" | grep -qi 'Downloading sample data' \
            && fail "логи: TileServer скачивает демо-данные — ваш файл не найден"
        printf '%s\n' "$log" | grep -qi 'missing data source' \
            && fail "логи: стиль ссылается на отсутствующий источник данных"
        printf '%s\n' "$log" | grep -qi 'The specified path for' \
            && fail "логи: в контейнере нет каталога из options.paths"
        printf '%s\n' "$log" | grep -qi 'Font not found' \
            && warn "логи: не найден шрифт для подписей"
        printf '%s\n' "$log" | grep -qi 'Startup complete' \
            && ok "логи: Startup complete"
    fi
fi

# ---------------------------------------------------------------------------
section '4. HTTP-маршруты'
# ---------------------------------------------------------------------------
if ! command -v curl >/dev/null 2>&1; then
    warn "curl не установлен — HTTP-проверки пропущены"
else
    for path in /healthz /maps/health /maps/styles.json \
                /maps/styles/northwestern/style.json /data/northwestern.json; do
        code="$(http_code "${BASE}${path}")"
        case "$code" in
            200|204) ok "$path -> $code" ;;
            000)     fail "$path -> нет соединения (nginx слушает порт $WEB_PORT?)" ;;
            401)     warn "$path -> 401 (карты должны быть без пароля; проверьте nginx.conf)" ;;
            404)     fail "$path -> 404 (маршрут или файл отсутствует)" ;;
            *)       warn "$path -> $code" ;;
        esac
    done

    if command -v curl >/dev/null 2>&1; then
        styles="$(curl -s --max-time 5 "${BASE}/maps/styles.json" 2>/dev/null)"
        if printf '%s' "$styles" | grep -q 'northwestern'; then
            ok "TileServer отдаёт стиль 'northwestern' в /maps/styles.json"
        else
            fail "в /maps/styles.json нет 'northwestern' (проверьте config.styles)"
        fi

        style="$(curl -s --max-time 5 "${BASE}/maps/styles/northwestern/style.json" 2>/dev/null)"
        if printf '%s' "$style" | grep -q 'northwestern'; then
            ok "style.json содержит ссылку на источник northwestern"
        elif [ -n "$style" ]; then
            warn "style.json получен, но ссылки на northwestern нет"
        fi
    fi

    code="$(http_code "http://127.0.0.1:${TILES_PORT}/health")"
    if [ "$code" = "200" ]; then
        ok "прямой порт ${TILES_PORT} -> 200"
    else
        fail "прямой порт ${TILES_PORT} -> $code (проверьте ports в compose)"
    fi
fi

# ---------------------------------------------------------------------------
section 'Итог'
# ---------------------------------------------------------------------------
if [ "$FAIL" -eq 0 ] && [ "$WARN" -eq 0 ]; then
    printf 'Всё в порядке. Откройте %s и раздел «Карта».\n' "$BASE"
    exit 0
fi

if [ "$FAIL" -gt 0 ]; then
    printf 'Ошибок: %s, предупреждений: %s.\n' "$FAIL" "$WARN"
    printf 'Смотрите MAPS.md, раздел «Почему не получилось» и «Частые симптомы».\n'
    exit 1
fi

printf 'Предупреждений: %s. Карта может работать частично.\n' "$WARN"
exit 0
