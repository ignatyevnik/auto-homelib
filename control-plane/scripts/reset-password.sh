#!/usr/bin/env bash
# Reset a Control Plane password on the homelab host.
#
#   sudo bash control-plane/scripts/reset-password.sh [username]
#
# Username defaults to "admin". The new password is asked twice on a terminal;
# when stdin is not a terminal (automation), the first line of stdin is used.
# All existing sessions are dropped and the service is restarted, which also
# clears the in-memory login rate limiter.
set -euo pipefail

INSTALL_DIR="${CONTROL_PLANE_INSTALL_DIR:-/opt/homelab-control-plane}"
DATA_DIR="${CONTROL_PLANE_DATA_DIR:-/var/lib/homelab-control-plane}"
DB_PATH="${CONTROL_PLANE_DB:-$DATA_DIR/control.db}"
PYTHON="$INSTALL_DIR/backend/.venv/bin/python"
USERNAME="${1:-admin}"

[[ "$(id -u)" -eq 0 ]] || { echo "Run as root" >&2; exit 1; }
[[ -f "$DB_PATH" ]] || { echo "Database not found: $DB_PATH (is the panel installed?)" >&2; exit 1; }
[[ -x "$PYTHON" ]] || { echo "Python venv not found: $PYTHON" >&2; exit 1; }

if [[ -t 0 ]]; then
    read -r -s -p "Новый пароль (минимум 10 символов): " PASSWORD; echo
    read -r -s -p "Повторите пароль: " CONFIRM; echo
    [[ "$PASSWORD" == "$CONFIRM" ]] || { echo "Пароли не совпадают" >&2; exit 1; }
else
    IFS= read -r PASSWORD
fi

[[ "${#PASSWORD}" -ge 10 ]] || { echo "Слишком короткий пароль: нужно минимум 10 символов" >&2; exit 1; }

NEW_PASSWORD="$PASSWORD" DB_PATH="$DB_PATH" USERNAME="$USERNAME" INSTALL_DIR="$INSTALL_DIR" \
    "$PYTHON" - <<'PY'
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.environ["INSTALL_DIR"], "backend"))

from app.auth import hash_password

db_path = os.environ["DB_PATH"]
username = os.environ["USERNAME"]
password = os.environ["NEW_PASSWORD"]

connection = sqlite3.connect(db_path)
try:
    row = connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        sys.exit(f"user {username!r} not found")
    connection.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (hash_password(password), row[0]),
    )
    connection.execute("DELETE FROM sessions")
    connection.commit()
finally:
    connection.close()

print(f"password updated for {username!r}; sessions cleared")
PY

systemctl try-restart homelab-control-plane.service 2>/dev/null || true
echo "[control-plane] готово: заходите в /apps/ с новым паролем"
