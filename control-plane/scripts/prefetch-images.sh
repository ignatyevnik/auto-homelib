#!/usr/bin/env bash
# Prefetch application images as OCI layouts on HDD2.
# Does not pull images into Docker and does not start containers.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CATALOG="${CATALOG:-$SCRIPT_DIR/../catalog/apps.json}"
ROOT="${ROOT:-/mnt/hdd2/docker/offline-images}"
APP_FILTER=""
DRY_RUN=0
SKOPEO="${SKOPEO:-skopeo}"

usage() {
    cat <<EOF
Usage: $0 [--root DIR] [--catalog FILE] [--app ID] [--dry-run]

Downloads every image from control-plane/catalog/apps.json into an OCI
layout under ROOT. Images are NOT loaded into Docker and no containers
are created.

Environment:
  ROOT       destination, default /mnt/hdd2/docker/offline-images
  CATALOG    catalog path, default ../catalog/apps.json
  SKOPEO     skopeo binary, default skopeo
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --root) ROOT="$2"; shift 2 ;;
        --catalog) CATALOG="$2"; shift 2 ;;
        --app) APP_FILTER="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
    esac
done

[[ -f "$CATALOG" ]] || { echo "Catalog not found: $CATALOG" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
command -v "$SKOPEO" >/dev/null || { echo "skopeo is required: apt install skopeo" >&2; exit 1; }

mkdir -p "$ROOT"
AVAIL_KB="$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')"
if [[ -n "$AVAIL_KB" && "$AVAIL_KB" -lt 5242880 ]]; then
    echo "WARNING: less than 5 GiB free on $ROOT" >&2
fi

mapfile -t IMAGES < <(python3 - "$CATALOG" "$APP_FILTER" <<'PY'
import json
import sys
from pathlib import Path

catalog = Path(sys.argv[1])
app_filter = sys.argv[2] if len(sys.argv) > 2 else ""
data = json.loads(catalog.read_text(encoding="utf-8"))
for app in data.get("apps", []):
    app_id = app.get("id", "")
    if app_filter and app_id != app_filter:
        continue
    for image in app.get("images", []):
        ref = image.get("ref", "")
        role = image.get("role", "main")
        if ref:
            print(f"{app_id}\t{role}\t{ref}")
PY
)

if [[ ${#IMAGES[@]} -eq 0 ]]; then
    echo "No images selected." >&2
    exit 1
fi

echo "Catalog: $CATALOG"
echo "Root:    $ROOT"
echo "Images:  ${#IMAGES[@]}"
echo

failed=0
index_file="$ROOT/images.lock"
: > "$index_file"

for row in "${IMAGES[@]}"; do
    IFS=$'\t' read -r app role ref <<< "$row"
    dest="$ROOT/$app/$role"
    meta="$dest/.meta"

    if [[ -f "$dest/.complete" && -f "$meta" ]] && grep -Fqx "ref=$ref" "$meta"; then
        echo "[SKIP] $app/$role $ref"
        grep -E '^(app|role|ref|digest)=' "$meta" >> "$index_file" || true
        echo >> "$index_file"
        continue
    fi

    echo "[INSPECT] $app/$role $ref"
    inspect="$("$SKOPEO" inspect --override-os linux --override-arch amd64 \
        --format '{{.Digest}}' "docker://$ref" 2>/dev/null || true)"
    if [[ -z "$inspect" ]]; then
        echo "[FAIL] cannot inspect $ref" >&2
        failed=$((failed + 1))
        continue
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        echo "[DRY] $ref -> $dest (digest $inspect)"
        continue
    fi

    tmp="$dest.tmp.$$"
    rm -rf "$tmp"
    mkdir -p "$(dirname "$dest")"

    echo "[COPY] $ref"
    if ! "$SKOPEO" copy --retry-times 3 --override-os linux --override-arch amd64 \
        "docker://$ref" "oci:$tmp:latest"; then
        echo "[FAIL] copy $ref" >&2
        rm -rf "$tmp"
        failed=$((failed + 1))
        continue
    fi

    rm -rf "$dest"
    mv "$tmp" "$dest"
    {
        echo "app=$app"
        echo "role=$role"
        echo "ref=$ref"
        echo "digest=$inspect"
        echo "arch=amd64"
        echo "copied_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    } > "$meta"
    touch "$dest/.complete"
    cat "$meta" >> "$index_file"
    echo >> "$index_file"
    echo "[OK] $app/$role"
done

echo
echo "Done. Failed: $failed"
echo "Index: $index_file"
exit "$failed"
