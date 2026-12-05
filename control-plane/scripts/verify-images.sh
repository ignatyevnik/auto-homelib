#!/usr/bin/env bash
# Verify prefetched OCI layouts and print their digests.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${ROOT:-/mnt/hdd2/docker/offline-images}"
SKOPEO="${SKOPEO:-skopeo}"

[[ -d "$ROOT" ]] || { echo "Root not found: $ROOT" >&2; exit 1; }
command -v "$SKOPEO" >/dev/null || { echo "skopeo is required" >&2; exit 1; }

failed=0
while IFS= read -r -d '' meta; do
    dir="$(dirname "$meta")"
    ref="$(grep -E '^ref=' "$meta" | cut -d= -f2- || true)"
    digest="$(grep -E '^digest=' "$meta" | cut -d= -f2- || true)"
    app="$(grep -E '^app=' "$meta" | cut -d= -f2- || true)"
    role="$(grep -E '^role=' "$meta" | cut -d= -f2- || true)"
    if "$SKOPEO" inspect "oci:$dir:latest" >/dev/null 2>&1; then
        echo "[OK]   $app/$role $ref"
        echo "       digest=$digest"
    else
        echo "[FAIL] $app/$role $ref" >&2
        failed=$((failed + 1))
    fi
done < <(find "$ROOT" -name .meta -print0)

echo "Failed: $failed"
exit "$failed"
