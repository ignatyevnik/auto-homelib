from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Settings
from .db import utc_now

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
COOKIE_NAME = "cp_session"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = _unb64(salt_b64)
        expected = _unb64(digest_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def session_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    connection: sqlite3.Connection,
    settings: Settings,
    user_id: int,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    created = datetime.now(timezone.utc)
    expires = created + timedelta(seconds=settings.session_ttl_seconds)
    connection.execute(
        "INSERT INTO sessions (token_hash, user_id, csrf_token, created_at, expires_at, ip, user_agent) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session_token_hash(token),
            user_id,
            csrf,
            created.isoformat(timespec="seconds"),
            expires.isoformat(timespec="seconds"),
            ip,
            (user_agent or "")[:300],
        ),
    )
    connection.commit()
    return token, csrf


def get_session(connection: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    row = connection.execute(
        """
        SELECT s.*, u.username
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (session_token_hash(token),),
    ).fetchone()
    if not row:
        return None
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return None
    if expires <= datetime.now(timezone.utc):
        connection.execute("DELETE FROM sessions WHERE id = ?", (row["id"],))
        connection.commit()
        return None
    return row


def delete_session(connection: sqlite3.Connection, token: str) -> None:
    connection.execute("DELETE FROM sessions WHERE token_hash = ?", (session_token_hash(token),))
    connection.commit()


def user_count(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT COUNT(*) AS n FROM users").fetchone()
    return int(row["n"]) if row else 0


def create_user(connection: sqlite3.Connection, username: str, password: str) -> int:
    username = username.strip()
    if not username or len(username) > 64:
        raise ValueError("invalid username")
    password_hash = hash_password(password)
    cursor = connection.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, password_hash, utc_now()),
    )
    connection.commit()
    return int(cursor.lastrowid)


def find_user(connection: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()


def setup_token(settings: Settings) -> str:
    if settings.setup_token_env:
        return settings.setup_token_env
    path = settings.setup_token_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def verify_setup_token(settings: Settings, candidate: str) -> bool:
    return hmac.compare_digest(candidate.strip(), setup_token(settings))


class LoginRateLimiter:
    def __init__(self, attempts: int = 5, window_seconds: int = 300) -> None:
        self.attempts = attempts
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = {}

    def allowed(self, key: str) -> bool:
        now = time.time()
        bucket = [stamp for stamp in self._buckets.get(key, []) if now - stamp < self.window_seconds]
        self._buckets[key] = bucket
        return len(bucket) < self.attempts

    def record_failure(self, key: str) -> None:
        self._buckets.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        self._buckets.pop(key, None)
