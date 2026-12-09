#!/usr/bin/env bash
# Build and start the standalone Converter MVP, then add the nginx route.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONVERTER_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$CONVERTER_DIR/.." && pwd)"

[[ "$(id -u)" -eq 0 ]] || { echo "Run as root" >&2; exit 1; }

if [[ ! -f "$CONVERTER_DIR/.env" ]]; then
    echo "Create converter/.env first:" >&2
    echo "  cp converter/.env.example converter/.env" >&2
    echo "  nano converter/.env" >&2
    exit 1
fi

echo "[converter] building image"
docker compose -f "$CONVERTER_DIR/docker-compose.yml" --env-file "$CONVERTER_DIR/.env" up -d --build

echo "[converter] waiting for health"
for _ in $(seq 1 60); do
    if curl -fsS http://127.0.0.1:8096/api/health >/dev/null 2>&1; then
        echo "[converter] healthy"
        break
    fi
    sleep 2
done
if ! curl -fsS http://127.0.0.1:8096/api/health >/dev/null 2>&1; then
    echo "Converter did not become healthy" >&2
    docker logs homelab-converter --tail=80 >&2 || true
    exit 1
fi

echo "[converter] installing nginx snippet"
install -d -m 755 "$REPO_ROOT/nginx/conf.d"
install -m 644 "$CONVERTER_DIR/nginx/convert.conf" "$REPO_ROOT/nginx/conf.d/convert.conf"
docker compose -f "$REPO_ROOT/docker-compose.yml" exec -T nginx nginx -t
docker compose -f "$REPO_ROOT/docker-compose.yml" up -d --force-recreate nginx

echo "[converter] installed"
echo "Open: http://192.168.1.38:24/convert/"
