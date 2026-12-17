from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    db_path: Path
    catalog_path: Path
    setup_token_path: Path
    setup_token_env: str | None
    host: str
    port: int
    session_ttl_seconds: int
    secure_cookies: bool
    read_only: bool
    allow_install: bool
    backup_retention: int
    ram_mb: int
    reserve_mb: int
    appdata_root: Path
    appdata_quota_gb: int
    min_free_disk_gb: int
    upgrade_pending: bool
    docker_host: str
    docker_api_version: str
    app_name: str = "HomeLab Control Plane"
    allow_container_actions: bool = False
    protected_containers: tuple[str, ...] = ("homelab-socket-proxy", "homelib-nginx")


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("CONTROL_PLANE_DATA_DIR", "/var/lib/homelab-control-plane"))
    catalog_default = Path(__file__).resolve().parents[2] / "catalog" / "apps.json"
    protected = tuple(
        name.strip()
        for name in os.environ.get(
            "CONTROL_PLANE_PROTECTED_CONTAINERS", "homelab-socket-proxy,homelib-nginx"
        ).split(",")
        if name.strip()
    )
    return Settings(
        data_dir=data_dir,
        db_path=Path(os.environ.get("CONTROL_PLANE_DB", str(data_dir / "control.db"))),
        catalog_path=Path(os.environ.get("CONTROL_PLANE_CATALOG", str(catalog_default))),
        setup_token_path=Path(
            os.environ.get("CONTROL_PLANE_SETUP_TOKEN_FILE", str(data_dir / "setup-token"))
        ),
        setup_token_env=os.environ.get("CONTROL_PLANE_SETUP_TOKEN"),
        host=os.environ.get("CONTROL_PLANE_HOST", "127.0.0.1"),
        port=_int("CONTROL_PLANE_PORT", 8095),
        session_ttl_seconds=_int("CONTROL_PLANE_SESSION_TTL", 86400),
        secure_cookies=_bool("CONTROL_PLANE_SECURE_COOKIES"),
        read_only=_bool("CONTROL_PLANE_READ_ONLY", True),
        allow_install=_bool("CONTROL_PLANE_ALLOW_INSTALL", False),
        backup_retention=max(1, _int("CONTROL_PLANE_BACKUP_RETENTION", 5)),
        ram_mb=_int("CONTROL_PLANE_RAM_MB", 16384),
        reserve_mb=_int("CONTROL_PLANE_RESERVE_MB", 4096),
        appdata_root=Path(os.environ.get("CONTROL_PLANE_APPDATA_ROOT", "/mnt/hdd2/docker/apps")),
        appdata_quota_gb=max(1, _int("CONTROL_PLANE_APPDATA_QUOTA_GB", 50)),
        min_free_disk_gb=max(1, _int("CONTROL_PLANE_MIN_FREE_DISK_GB", 5)),
        upgrade_pending=_bool("CONTROL_PLANE_UPGRADE_PENDING", True),
        docker_host=os.environ.get("DOCKER_HOST", "tcp://127.0.0.1:2375"),
        docker_api_version=os.environ.get("CONTROL_PLANE_DOCKER_API", ""),
        allow_container_actions=_bool("CONTROL_PLANE_ALLOW_CONTAINER_ACTIONS", False),
        protected_containers=protected,
    )
