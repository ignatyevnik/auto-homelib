#!/usr/bin/env bash
# ============================================================================
# HomeLab game mode
#
# Пока поднят игровой сервер (ASKA / Valheim), останавливает все контейнеры,
# кроме дашборда (homelib-nginx) и socket-proxy панели. Когда игровой сервер
# останавливается — поднимает всё обратно (только то, что останавливал сам).
#
# Команды:
#   game-mode.sh reconcile   # привести состояние к текущему (вызывает watcher)
#   game-mode.sh status      # что происходит
#   game-mode.sh on          # принудительно освободить ресурсы (manual hold)
#   game-mode.sh off         # снять hold и вернуть контейнеры
#
# Переменные:
#   GAME_MODE_KEEP     контейнеры, которые не трогаем (по умолчанию nginx + socket-proxy)
#   GAME_MODE_SERVERS  имена игровых контейнеров (по умолчанию aska-server valheim-server)
#   GAME_MODE_STOP_GRACE  таймаут docker stop, секунды (20)
#
# Дополнительно: контейнер можно пометить label homelab.game=true (тогда имя не
# важно) или homelab.keep-running=true (не останавливать никогда).
# ============================================================================
set -uo pipefail

STATE_DIR="${GAME_MODE_STATE_DIR:-/var/lib/homelab-game-mode}"
STATE_FILE="${STATE_DIR}/stopped.txt"
HOLD_FILE="${STATE_DIR}/hold"
LOCK_FILE="${STATE_DIR}/lock"
LOG_FILE="${STATE_DIR}/game-mode.log"

KEEP_NAMES="${GAME_MODE_KEEP:-homelib-nginx homelab-socket-proxy}"
GAME_NAMES="${GAME_MODE_SERVERS:-aska-server valheim-server}"
STOP_GRACE="${GAME_MODE_STOP_GRACE:-20}"
PARALLEL="${GAME_MODE_PARALLEL:-4}"

mkdir -p "${STATE_DIR}" 2>/dev/null || true
: >> "${LOG_FILE}" 2>/dev/null || true

log() { printf '%s %s\n' "$(date -Is)" "$*" >> "${LOG_FILE}" 2>/dev/null || true; }

word_in() {
    local needle="$1" haystack="$2" word
    for word in ${haystack}; do
        [[ "${word}" == "${needle}" ]] && return 0
    done
    return 1
}

# Таблица: имя, keep-label, game-label
running_table() {
    docker ps --format '{{.Names}}{{"\t"}}{{.Label "homelab.keep-running"}}{{"\t"}}{{.Label "homelab.game"}}'
}

game_servers_running() {
    local name keep game out=""
    while IFS=$'\t' read -r name keep game; do
        [[ -z "${name}" ]] && continue
        if [[ "${game}" == "true" ]] || word_in "${name}" "${GAME_NAMES}"; then
            out+="${name} "
        fi
    done < <(running_table)
    printf '%s' "${out}"
}

pause_others() {
    local games=" $* " name keep game stop_list=()
    while IFS=$'\t' read -r name keep game; do
        [[ -z "${name}" ]] && continue
        [[ "${keep}" == "true" ]] && continue
        word_in "${name}" "${KEEP_NAMES}" && continue
        [[ "${game}" == "true" ]] && continue
        [[ "${games}" == *" ${name} "* ]] && continue
        stop_list+=("${name}")
    done < <(running_table)

    ((${#stop_list[@]} == 0)) && return 0

    # сначала фиксируем список, чтобы успеть вернуть всё даже после SIGKILL
    local name
    for name in "${stop_list[@]}"; do
        grep -qxF -- "${name}" "${STATE_FILE}" 2>/dev/null || printf '%s\n' "${name}" >> "${STATE_FILE}"
    done

    log "game mode ON (${games// /,}): останавливаю ${stop_list[*]}"
    printf '%s\n' "${stop_list[@]}" | xargs -r -P "${PARALLEL}" -I{} docker stop -t "${STOP_GRACE}" {} >/dev/null 2>&1 || true
}

resume_others() {
    [[ -f "${STATE_FILE}" ]] || return 0
    local name names=()
    mapfile -t names < "${STATE_FILE}"
    rm -f "${STATE_FILE}"
    ((${#names[@]} == 0)) && return 0

    log "game mode OFF: возвращаю ${names[*]}"
    for name in "${names[@]}"; do
        docker start "${name}" >/dev/null 2>&1 || log "не удалось запустить ${name}"
    done
}

reconcile() {
    local games want_pause=0
    games="$(game_servers_running)"
    [[ -n "${games}" || -f "${HOLD_FILE}" ]] && want_pause=1

    if ((want_pause)); then
        pause_others ${games}
    else
        resume_others
    fi
}

status() {
    local games
    games="$(game_servers_running)"
    echo "Игровые серверы: ${games:-нет}"
    [[ -f "${HOLD_FILE}" ]] && echo "Ручной режим: включён (game-off чтобы снять)"
    if [[ -f "${STATE_FILE}" ]]; then
        echo "Режим: ЭКОНОМИЯ (игровой сервер поднят, прочие контейнеры остановлены)"
        sed 's/^/  остановлен: /' "${STATE_FILE}"
    else
        echo "Режим: обычный (все контейнеры работают)"
    fi
    echo "Не трогаем: ${KEEP_NAMES}"
    echo "Игровые: ${GAME_NAMES}"
}

main() {
    exec 9>"${LOCK_FILE}" 2>/dev/null || true
    command -v flock >/dev/null 2>&1 && { flock -n 9 || exit 0; }

    case "${1:-reconcile}" in
        reconcile) reconcile ;;
        status) status ;;
        on)
            mkdir -p "${STATE_DIR}" 2>/dev/null || true
            : > "${HOLD_FILE}"
            reconcile
            status
            ;;
        off)
            rm -f "${HOLD_FILE}"
            resume_others
            status
            ;;
        *)
            echo "Usage: $0 [reconcile|status|on|off]" >&2
            exit 2
            ;;
    esac
}

main "$@"
