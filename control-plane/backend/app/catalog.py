from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import Settings

REQUIRED_APP_FIELDS = {"id", "name", "category", "description", "images", "min_ram_mb", "disk_gb"}


class CatalogError(ValueError):
    pass


def load_catalog(settings: Settings) -> list[dict[str, Any]]:
    path: Path = settings.catalog_path
    if not path.exists():
        raise CatalogError(f"catalog not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"invalid catalog JSON: {exc}") from exc

    apps = payload.get("apps")
    if not isinstance(apps, list):
        raise CatalogError("catalog.apps must be a list")

    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in apps:
        if not isinstance(item, dict):
            raise CatalogError("catalog app must be an object")
        missing = REQUIRED_APP_FIELDS - set(item)
        if missing:
            raise CatalogError(f"app {item.get('id', '?')} missing {sorted(missing)}")
        app_id = str(item["id"])
        if app_id in seen:
            raise CatalogError(f"duplicate app id: {app_id}")
        seen.add(app_id)
        images = item.get("images")
        if not isinstance(images, list) or not images:
            raise CatalogError(f"app {app_id} has no images")
        for image in images:
            if not isinstance(image, dict) or not image.get("ref"):
                raise CatalogError(f"app {app_id} has an invalid image entry")
        item["id"] = app_id
        result.append(item)
    return result


def find_app(apps: list[dict[str, Any]], app_id: str) -> dict[str, Any] | None:
    return next((app for app in apps if app["id"] == app_id), None)


def install_state(connection: sqlite3.Connection, app_id: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()


def install_block_reason(
    app: dict[str, Any],
    settings: Settings,
    connection: sqlite3.Connection,
) -> str | None:
    if app.get("requires_upgrade") and settings.upgrade_pending:
        return "requires RAM/SSD upgrade"
    if not app.get("install"):
        return "install recipe is not ready yet"
    available = settings.ram_mb - settings.reserve_mb
    if int(app.get("min_ram_mb", 0)) > available:
        return f"needs {app['min_ram_mb']} MB RAM, only {available} MB in budget"
    return None


def public_app(
    app: dict[str, Any],
    settings: Settings,
    connection: sqlite3.Connection,
) -> dict[str, Any]:
    state = install_state(connection, app["id"])
    installed = bool(state["installed"]) if state else False
    enabled = bool(state["enabled"]) if state else False
    autostart = bool(state["autostart"]) if state else False
    reason = install_block_reason(app, settings, connection)
    if not installed and not settings.allow_install and reason is None:
        reason = "installation is disabled (CONTROL_PLANE_ALLOW_INSTALL=false)"
    return {
        **app,
        "installed": installed,
        "enabled": enabled,
        "autostart": autostart,
        "state": state["state"] if state else "not_installed",
        "can_install": reason is None,
        "install_blocked_reason": reason,
    }


def search_apps(
    apps: list[dict[str, Any]],
    *,
    query: str = "",
    category: str = "",
) -> list[dict[str, Any]]:
    query = query.strip().lower()
    category = category.strip().lower()
    result: list[dict[str, Any]] = []
    for app in apps:
        if category and app.get("category", "").lower() != category:
            continue
        if query:
            haystack = " ".join(
                str(app.get(key, ""))
                for key in ("id", "name", "category", "description")
            ).lower()
            if query not in haystack:
                continue
        result.append(app)
    return result
