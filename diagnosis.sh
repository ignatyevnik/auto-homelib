#!/usr/bin/env bash
# ============================================================================
# diagnosis.sh — быстрая проверка HomeLab на сервере
# Ничего не меняет, только печатает состояние.
# ============================================================================

cd "$(dirname "$0")" || exit 1

if [ -f .env ]; then
    # shellcheck disable=SC1091
    . ./.env 2>/dev/null || true
fi

IP="${SERVER_IP:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
PORT="${SERVER_PORT:-24}"

echo "=== Диагностика HomeLab ==="

echo
echo "1. IP сервера:"
ip -brief addr show 2>/dev/null | grep -v '^lo' || ip addr show | grep 'inet ' | grep -v 127.0.0.1

echo
echo "2. Порт ${PORT}:"
ss -tlnp 2>/dev/null | grep ":${PORT}" || echo "  порт ${PORT} не слушается"

echo
echo "3. Контейнеры:"
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

echo
echo "4. HTTP через localhost:"
for path in /healthz / /maps/health /maps/styles.json; do
    printf '  %-22s -> ' "$path"
    curl -s -o /dev/null -w '%{http_code}\n' --max-time 3 "http://localhost:${PORT}${path}" || echo 'нет соединения'
done

echo
echo "5. HTTP через IP ${IP}:"
curl -s -o /dev/null -w "  http://${IP}:${PORT}/ -> %{http_code}\n" --max-time 3 "http://${IP}:${PORT}/" || echo '  нет соединения'

echo
echo "6. Firewall (ufw):"
sudo ufw status 2>/dev/null | head -5 || echo "  ufw недоступен"

echo
echo "7. Ошибки nginx:"
docker logs homelib-nginx --tail 30 2>&1 | grep -iE 'error|crit|alert|emerg' | tail -10 || echo "  ошибок нет"

echo
echo "8. Ошибки TileServer:"
docker logs homelib-tileserver --tail 30 2>&1 | grep -iE 'error|missing|raw data|sample' | tail -10 || echo "  ошибок нет"

echo
echo "Подробная диагностика карт: bash scripts/maps-doctor.sh"
