#!/usr/bin/env bash
# Stop and remove the Control Plane integration. Existing containers and data
# are left untouched. Use --purge-data to delete the panel SQLite/setup token.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
INSTALL_DIR="/opt/homelab-control-plane"
DATA_DIR="/var/lib/homelab-control-plane"
ENV_FILE="/etc/homelab-control-plane.env"
SERVICE_NAME="homelab-control-plane.service"
PURGE_DATA=0

for arg in "$@"; do
    case "$arg" in
        --purge-data) PURGE_DATA=1 ;;
        -h|--help)
            echo "Usage: $0 [--purge-data]"
            exit 0
            ;;
        *) echo "Unknown argument: $arg" >&2; exit 2 ;;
    esac
done

[[ "$(id -u)" -eq 0 ]] || { echo "Run as root" >&2; exit 1; }

echo "[control-plane] stopping service"
systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
rm -f "/etc/systemd/system/$SERVICE_NAME"
systemctl daemon-reload

echo "[control-plane] stopping socket proxy"
if [[ -f "$INSTALL_DIR/deploy/docker-compose.socket-proxy.yml" ]]; then
    docker compose -f "$INSTALL_DIR/deploy/docker-compose.socket-proxy.yml" down || true
fi

echo "[control-plane] removing nginx snippet"
rm -f "$REPO_ROOT/nginx/conf.d/control-plane.conf"
if [[ -f "$REPO_ROOT/docker-compose.yml" ]]; then
    if ! docker compose -f "$REPO_ROOT/docker-compose.yml" exec -T nginx nginx -t; then
        echo "nginx config test failed after snippet removal" >&2
    else
        docker compose -f "$REPO_ROOT/docker-compose.yml" up -d --force-recreate nginx || true
    fi
fi

echo "[control-plane] removing installed backend"
rm -rf "$INSTALL_DIR"
rm -f "$ENV_FILE"

if [[ "$PURGE_DATA" -eq 1 ]]; then
    echo "[control-plane] purging data directory"
    rm -rf "$DATA_DIR"
else
    echo "[control-plane] data kept in $DATA_DIR (use --purge-data to remove)"
fi

echo "[control-plane] done"
