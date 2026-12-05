#!/usr/bin/env bash
# Preflight checks for the Control Plane. Does not change anything.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ERRORS=0
WARNINGS=0

ok() { echo "[ OK ] $*"; }
warn() { echo "[WARN] $*"; WARNINGS=$((WARNINGS + 1)); }
fail() { echo "[FAIL] $*"; ERRORS=$((ERRORS + 1)); }

echo "HomeLab Control Plane preflight"
echo "repo: $REPO_ROOT"
echo

[[ "$(id -u)" -eq 0 ]] && ok "running as root" || warn "not running as root (install will need sudo)"

command -v python3 >/dev/null && ok "python3: $(python3 --version)" || fail "python3 not found"
command -v docker >/dev/null && ok "docker: $(docker --version)" || fail "docker not found"
docker compose version >/dev/null 2>&1 && ok "docker compose available" || fail "docker compose not available"

if command -v curl >/dev/null; then ok "curl available"; else fail "curl not found (required by installer)"; fi
if command -v skopeo >/dev/null; then ok "skopeo available"; else warn "skopeo not installed (required only for image prefetch)"; fi

if [[ -f "$REPO_ROOT/control-plane/backend/requirements.txt" ]]; then
    ok "backend requirements found"
else
    fail "control-plane/backend/requirements.txt missing"
fi

if [[ -f "$REPO_ROOT/control-plane/catalog/apps.json" ]]; then
    ok "catalog found"
else
    fail "control-plane/catalog/apps.json missing"
fi

if grep -q 'include /etc/nginx/conf.d/\*.conf;' "$REPO_ROOT/nginx/nginx.conf" 2>/dev/null; then
    ok "nginx include for conf.d present"
else
    fail "nginx.conf is missing include /etc/nginx/conf.d/*.conf;"
fi

if grep -q './nginx/conf.d:/etc/nginx/conf.d:ro' "$REPO_ROOT/docker-compose.yml" 2>/dev/null; then
    ok "nginx conf.d mount present"
else
    fail "docker-compose.yml is missing ./nginx/conf.d mount"
fi

if grep -q 'host.docker.internal:host-gateway' "$REPO_ROOT/docker-compose.yml" 2>/dev/null; then
    ok "nginx host-gateway mapping present"
else
    fail "docker-compose.yml is missing host.docker.internal mapping"
fi

if command -v ss >/dev/null; then
    if ss -lntp 2>/dev/null | grep -q ':8095 '; then
        fail "port 8095 is already in use"
    else
        ok "port 8095 is free"
    fi
    if ss -lntp 2>/dev/null | grep -q ':2375 '; then
        warn "port 2375 is already in use (socket proxy or another Docker API)"
    else
        ok "port 2375 is free"
    fi
fi

if [[ -d /mnt/hdd2/docker ]]; then
    ok "/mnt/hdd2/docker exists"
else
    warn "/mnt/hdd2/docker not found"
fi

if command -v free >/dev/null; then
    RAM_MB="$(free -m | awk '/^Mem:/ {print $2}')"
    echo "[INFO] RAM: ${RAM_MB} MB"
    if [[ "$RAM_MB" -lt 15000 ]]; then
        warn "less than 16 GB RAM; keep CONTROL_PLANE_READ_ONLY=true and UPGRADE_PENDING=true"
    fi
fi

echo
echo "Errors: $ERRORS, warnings: $WARNINGS"
[[ "$ERRORS" -eq 0 ]]
