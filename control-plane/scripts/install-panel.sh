#!/usr/bin/env bash
# Install the Control Plane next to the existing HomeLab stack.
# The core compose project and its data are not modified; nginx is recreated
# only to load the prepared conf.d mount and snippet.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
CONTROL_DIR="$REPO_ROOT/control-plane"
INSTALL_DIR="/opt/homelab-control-plane"
DATA_DIR="/var/lib/homelab-control-plane"
ENV_FILE="/etc/homelab-control-plane.env"
SERVICE_NAME="homelab-control-plane.service"
PANEL_USER="homelab-control-plane"
DRY_RUN=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help)
            cat <<EOF
Usage: $0 [--dry-run]

Installs:
  - socket-proxy (127.0.0.1:2375)
  - Control Plane backend at $INSTALL_DIR
  - systemd unit $SERVICE_NAME
  - nginx snippet at $REPO_ROOT/nginx/conf.d/control-plane.conf

Does not change existing containers, volumes or the core compose project.
EOF
            exit 0
            ;;
        *) echo "Unknown argument: $arg" >&2; exit 2 ;;
    esac
done

if [[ "$(id -u)" -ne 0 ]]; then
    echo "Run as root: sudo bash $0" >&2
    exit 1
fi

say() { echo "[control-plane] $*"; }
run() {
    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

[[ -f "$CONTROL_DIR/backend/requirements.txt" ]] || { echo "backend requirements missing" >&2; exit 1; }
[[ -f "$CONTROL_DIR/catalog/apps.json" ]] || { echo "catalog missing" >&2; exit 1; }

BACKUP_DIR="/var/backups/homelab-control-plane/$(date +%Y%m%d-%H%M%S)"
say "backup: $BACKUP_DIR"
if [[ "$DRY_RUN" -eq 0 ]]; then
    install -d -m 700 "$BACKUP_DIR"
    cp -a "$REPO_ROOT/nginx/nginx.conf" "$BACKUP_DIR/nginx.conf" 2>/dev/null || true
    cp -a "$REPO_ROOT/docker-compose.yml" "$BACKUP_DIR/docker-compose.yml" 2>/dev/null || true
    cp -a "$REPO_ROOT/nginx/conf.d" "$BACKUP_DIR/conf.d" 2>/dev/null || true
    cp -a "$ENV_FILE" "$BACKUP_DIR/env" 2>/dev/null || true
fi

if ! id -u "$PANEL_USER" >/dev/null 2>&1; then
    say "creating system user $PANEL_USER"
    run useradd --system --home-dir "$INSTALL_DIR" --shell /usr/sbin/nologin "$PANEL_USER"
else
    say "system user exists"
fi

say "installing backend to $INSTALL_DIR"
run install -d -m 755 "$INSTALL_DIR" "$INSTALL_DIR/backend" "$INSTALL_DIR/catalog"
if [[ "$DRY_RUN" -eq 0 ]]; then
    if command -v rsync >/dev/null; then
        rsync -a --delete --exclude .venv --exclude __pycache__ \
            "$CONTROL_DIR/backend/" "$INSTALL_DIR/backend/"
    else
        rm -rf "$INSTALL_DIR/backend"
        mkdir -p "$INSTALL_DIR/backend"
        cp -a "$CONTROL_DIR/backend/." "$INSTALL_DIR/backend/"
    fi
    cp -a "$CONTROL_DIR/catalog/apps.json" "$INSTALL_DIR/catalog/apps.json"
fi

if [[ -x "$INSTALL_DIR/backend/.venv/bin/python" ]] && \
   "$INSTALL_DIR/backend/.venv/bin/python" -c 'import fastapi, uvicorn, httpx' >/dev/null 2>&1; then
    say "Python venv already has dependencies"
else
    say "creating Python venv"
    rm -rf "$INSTALL_DIR/backend/.venv"
    if python3 -c 'import fastapi, uvicorn, httpx, pydantic' >/dev/null 2>&1; then
        say "using system Python packages via --system-site-packages"
        run python3 -m venv --system-site-packages "$INSTALL_DIR/backend/.venv"
    else
        run python3 -m venv "$INSTALL_DIR/backend/.venv"
        say "installing Python dependencies"
        run "$INSTALL_DIR/backend/.venv/bin/pip" install --upgrade pip
        run "$INSTALL_DIR/backend/.venv/bin/pip" install -r "$INSTALL_DIR/backend/requirements.txt"
    fi
fi

say "creating data directory"
run install -d -m 700 -o "$PANEL_USER" -g "$PANEL_USER" "$DATA_DIR"
run install -d -m 755 -o "$PANEL_USER" -g "$PANEL_USER" /mnt/hdd2/docker/apps

if [[ ! -f "$ENV_FILE" ]]; then
    say "creating $ENV_FILE"
    run install -m 600 -o root -g root "$CONTROL_DIR/deploy/env.example" "$ENV_FILE"
    if [[ "$DRY_RUN" -eq 0 ]]; then
        {
            echo "CONTROL_PLANE_CATALOG=$INSTALL_DIR/catalog/apps.json"
        } >> "$ENV_FILE"
    fi
else
    say "keeping existing $ENV_FILE"
    if ! grep -q '^CONTROL_PLANE_CATALOG=' "$ENV_FILE"; then
        run sh -c "echo 'CONTROL_PLANE_CATALOG=$INSTALL_DIR/catalog/apps.json' >> '$ENV_FILE'"
    fi
fi

say "installing systemd unit"
run install -m 644 "$CONTROL_DIR/deploy/systemd/$SERVICE_NAME" "/etc/systemd/system/$SERVICE_NAME"
run systemctl daemon-reload
run systemctl enable --now "$SERVICE_NAME"

say "starting socket proxy"
run install -d -m 755 "$INSTALL_DIR/deploy"
run install -m 644 "$CONTROL_DIR/deploy/docker-compose.socket-proxy.yml" "$INSTALL_DIR/deploy/docker-compose.socket-proxy.yml"
run docker compose -f "$INSTALL_DIR/deploy/docker-compose.socket-proxy.yml" up -d

say "waiting for panel on 127.0.0.1:8095"
if [[ "$DRY_RUN" -eq 0 ]]; then
    for _ in $(seq 1 30); do
        if curl -fsS http://127.0.0.1:8095/healthz >/dev/null 2>&1; then
            say "panel is healthy"
            break
        fi
        sleep 1
    done
    if ! curl -fsS http://127.0.0.1:8095/healthz >/dev/null 2>&1; then
        echo "Panel did not become healthy. Check: journalctl -u $SERVICE_NAME -n 100" >&2
        exit 1
    fi
fi

if [[ "$DRY_RUN" -eq 0 ]] && command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q 'Status: active'; then
    say "allowing nginx bridge to reach panel port 8095"
    ufw allow from 172.16.0.0/12 to any port 8095 proto tcp comment 'homelab control plane' >/dev/null || true
fi

say "installing nginx snippet"
run install -d -m 755 "$REPO_ROOT/nginx/conf.d"
run install -m 644 "$CONTROL_DIR/deploy/nginx/control-plane.conf" "$REPO_ROOT/nginx/conf.d/control-plane.conf"

if [[ "$DRY_RUN" -eq 0 ]]; then
    say "recreating nginx to load the conf.d mount"
    docker compose -f "$REPO_ROOT/docker-compose.yml" up -d --force-recreate nginx
    sleep 4
    if ! docker compose -f "$REPO_ROOT/docker-compose.yml" exec -T nginx nginx -t; then
        echo "nginx config test failed; restoring snippet" >&2
        rm -f "$REPO_ROOT/nginx/conf.d/control-plane.conf"
        docker compose -f "$REPO_ROOT/docker-compose.yml" up -d --force-recreate nginx || true
        exit 1
    fi
    if ! curl -fsS http://127.0.0.1:24/healthz >/dev/null 2>&1; then
        echo "nginx health check failed" >&2
        exit 1
    fi
fi

echo
say "installed"
echo "Panel:       http://192.168.1.38:24/apps/"
echo "Direct:      http://127.0.0.1:8095/"
echo "Setup token: $DATA_DIR/setup-token"
echo "Logs:        journalctl -u $SERVICE_NAME"
echo
echo "First visit will ask for the setup token and a password."
echo "The panel starts in read-only mode; existing containers are not changed."
