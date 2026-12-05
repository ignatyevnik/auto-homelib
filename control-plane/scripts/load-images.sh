#!/usr/bin/env bash
# Load prefetched OCI images into the local Docker daemon.
# Run only after the planned RAM/SSD upgrade and only for apps you are ready to install.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${ROOT:-/mnt/hdd2/docker/offline-images}"
APP_FILTER=""
SKOPEO="${SKOPEO:-skopeo}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --root) ROOT="$2"; shift 2 ;;
        --app) APP_FILTER="$2"; shift 2 ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done

command -v "$SKOPEO" >/dev/null || { echo "skopeo is required" >&2; exit 1; }
[[ -d "$ROOT" ]] || { echo "Root not found: $ROOT" >&2; exit 1; }

failed=0
while IFS= read -r -d '' meta; do
    dir="$(dirname "$meta")"
    ref="$(grep -E '^ref=' "$meta" | cut -d= -f2- || true)"
    app="$(grep -E '^app=' "$meta" | cut -d= -f2- || true)"
    role="$(grep -E '^role=' "$meta" | cut -d= -f2- || true)"
    [[ -n "$ref" ]] || continue
    if [[ -n "$APP_FILTER" && "$app" != "$APP_FILTER" ]]; then
        continue
    fi
    echo "[LOAD] $app/$role $ref"
    if ! "$SKOPEO" copy "oci:$dir:latest" "docker-daemon:$ref"; then
        echo "[FAIL] $ref" >&2
        failed=$((failed + 1))
    else
        echo "[OK] $ref"
    fi
done < <(find "$ROOT" -name .meta -print0)

echo "Done. Failed: $failed"
exit "$failed"
