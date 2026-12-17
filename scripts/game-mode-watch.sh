#!/usr/bin/env bash
# ============================================================================
# HomeLab game mode watcher.
# Раз в несколько секунд приводит контейнеры к состоянию «игровой сервер
# поднят → всё лишнее остановлено; сервер остановлен → всё вернулось».
# Ставится systemd-юнитом homelab-game-mode.service (make game-mode).
# ============================================================================
set -u

GAME_MODE_BIN="${GAME_MODE_BIN:-/opt/homelab/game-mode.sh}"
INTERVAL="${GAME_MODE_INTERVAL:-5}"

[[ -x "${GAME_MODE_BIN}" ]] || { echo "нет ${GAME_MODE_BIN}" >&2; exit 1; }

while true; do
    "${GAME_MODE_BIN}" reconcile >/dev/null 2>&1 || true
    sleep "${INTERVAL}"
done
