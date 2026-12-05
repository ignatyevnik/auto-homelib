from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

from .config import Settings
from .db import log_event, utc_now


class InstallError(RuntimeError):
    pass


class ApplicationManager:
    """Installs and controls only applications created by this panel.

    Existing containers from the core stack are never started/stopped here.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = Path("/var/lib/homelab-control-plane/apps")
        self.apps_root = Path("/mnt/hdd2/docker/apps")

    def compose_path(self, app_id: str) -> Path:
        return self.root / app_id / "compose.json"

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["DOCKER_HOST"] = self.settings.docker_host
        return env

    def _docker(self, args: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[str]:
        if not shutil.which("docker"):
            raise InstallError("docker CLI is not installed")
        try:
            return subprocess.run(
                ["docker", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._env(),
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallError(f"docker command failed: {exc}") from exc

    def _compose(self, app_id: str, args: list[str], *, timeout: int = 300) -> subprocess.CompletedProcess[str]:
        if not shutil.which("docker"):
            raise InstallError("docker CLI is not installed")
        path = self.compose_path(app_id)
        if not path.exists():
            raise InstallError(f"compose file is missing for {app_id}")
        try:
            return subprocess.run(
                ["docker", "compose", "-p", f"homelab-app-{app_id}", "-f", str(path), *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=self._env(),
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallError(f"docker compose failed: {exc}") from exc

    def _image_exists(self, ref: str) -> bool:
        result = self._docker(["image", "inspect", ref])
        return result.returncode == 0

    def _port_free(self, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                return False
        return True

    def _main_image(self, app: dict[str, Any]) -> str:
        for image in app.get("images", []):
            if image.get("role", "main") == "main":
                return image["ref"]
        raise InstallError(f"app {app['id']} has no main image")

    def _compose_payload(self, app: dict[str, Any]) -> dict[str, Any]:
        install = app.get("install")
        if not isinstance(install, dict):
            raise InstallError(f"app {app['id']} is not installable yet")

        app_id = app["id"]
        app_dir = self.apps_root / app_id
        app_dir.mkdir(parents=True, exist_ok=True)

        volumes: list[str] = []
        for volume in install.get("volumes", []):
            source = str(volume["source"])
            if not source.startswith("/"):
                source = str(app_dir / source)
            source_path = Path(source)
            if not source_path.exists():
                source_path.mkdir(parents=True, exist_ok=True)
            suffix = ":ro" if volume.get("read_only") else ""
            volumes.append(f"{source}:{volume['target']}{suffix}")

        ports = [
            f"{port['host']}:{port['container']}"
            for port in install.get("ports", [])
        ]

        service: dict[str, Any] = {
            "image": self._main_image(app),
            "container_name": f"homelab-app-{app_id}",
            "restart": "unless-stopped",
            "ports": ports,
            "volumes": volumes,
            "environment": install.get("environment", {}),
            "labels": {
                "homelab.control-plane": "true",
                "homelab.app-id": app_id,
                "homelab.app-name": app["name"],
            },
            "logging": {
                "driver": "json-file",
                "options": {"max-size": "10m", "max-file": "3"},
            },
        }
        memory_mb = int(app.get("min_ram_mb", 256))
        service["mem_limit"] = f"{memory_mb}m"
        service["cpus"] = float(install.get("cpus", 1.0))
        if install.get("command"):
            service["command"] = install["command"]
        if install.get("healthcheck"):
            service["healthcheck"] = install["healthcheck"]

        return {
            "name": f"homelab-app-{app_id}",
            "services": {"main": service},
        }

    def install(self, connection: sqlite3.Connection, app: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.allow_install:
            raise InstallError("installation is disabled (CONTROL_PLANE_ALLOW_INSTALL=false)")
        if app.get("requires_upgrade") and self.settings.upgrade_pending:
            raise InstallError("this app requires the RAM/SSD upgrade")
        if not app.get("install"):
            raise InstallError("this app does not have an install recipe yet")

        app_id = app["id"]
        existing = connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
        if existing and existing["installed"]:
            raise InstallError("app is already installed")

        image = self._main_image(app)
        if not self._image_exists(image):
            raise InstallError(
                f"image is not loaded locally: {image}. Run control-plane/scripts/load-images.sh first"
            )
        for port in app["install"].get("ports", []):
            if not self._port_free(int(port["host"])):
                raise InstallError(f"host port {port['host']} is already in use")

        payload = self._compose_payload(app)
        path = self.compose_path(app_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        log_event(connection, "install_started", f"installing {app['name']}", app_id=app_id)
        result = self._compose(app_id, ["up", "-d"])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "compose failed")[-1500:]
            log_event(connection, "install_failed", detail, app_id=app_id, level="error")
            raise InstallError(detail)

        connection.execute(
            "INSERT INTO apps (id, installed, enabled, autostart, state, updated_at) "
            "VALUES (?, 1, 1, 1, 'running', ?) "
            "ON CONFLICT(id) DO UPDATE SET installed=1, enabled=1, autostart=1, state='running', updated_at=excluded.updated_at",
            (app_id, utc_now()),
        )
        connection.commit()
        log_event(connection, "install_finished", f"installed {app['name']}", app_id=app_id)
        return payload

    def control(self, connection: sqlite3.Connection, app_id: str, action: str) -> None:
        row = connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
        if not row or not row["installed"]:
            raise InstallError("only apps installed by the panel can be controlled")
        commands = {
            "start": ["start"],
            "stop": ["stop"],
            "restart": ["restart"],
        }
        if action not in commands:
            raise InstallError("unsupported action")
        result = self._compose(app_id, commands[action], timeout=120)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "compose failed")[-1000:]
            log_event(connection, f"{action}_failed", detail, app_id=app_id, level="error")
            raise InstallError(detail)
        state = "running" if action in {"start", "restart"} else "stopped"
        connection.execute(
            "UPDATE apps SET state = ?, enabled = ?, updated_at = ? WHERE id = ?",
            (state, 1 if action in {"start", "restart"} else 0, utc_now(), app_id),
        )
        connection.commit()
        log_event(connection, action, f"{action} {app_id}", app_id=app_id)

    def autostart(self, connection: sqlite3.Connection, apps: list[dict[str, Any]]) -> None:
        if not self.settings.allow_install:
            return
        by_id = {app["id"]: app for app in apps}
        rows = connection.execute(
            "SELECT id FROM apps WHERE installed = 1 AND enabled = 1 AND autostart = 1"
        ).fetchall()
        for row in rows:
            app_id = row["id"]
            if app_id not in by_id:
                continue
            try:
                result = self._compose(app_id, ["up", "-d"], timeout=120)
                if result.returncode == 0:
                    connection.execute(
                        "UPDATE apps SET state = 'running', updated_at = ? WHERE id = ?",
                        (utc_now(), app_id),
                    )
                    log_event(connection, "autostart", f"started {app_id}", app_id=app_id)
            except InstallError as exc:
                log_event(connection, "autostart_failed", str(exc), app_id=app_id, level="error")
        connection.commit()

    def check_update(self, app: dict[str, Any]) -> dict[str, Any]:
        image = self._main_image(app)
        local_result = self._docker(["image", "inspect", "--format", "{{index .RepoDigests 0}}", image])
        if local_result.returncode != 0:
            raise InstallError((local_result.stderr or "image is not loaded").strip())
        local_ref = local_result.stdout.strip()
        local_digest = local_ref.split("@", 1)[1] if "@" in local_ref else local_ref

        if not shutil.which("skopeo"):
            raise InstallError("skopeo is required to check updates (apt install skopeo)")
        try:
            remote = subprocess.run(
                ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{image}"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallError(f"skopeo failed: {exc}") from exc
        if remote.returncode != 0:
            raise InstallError((remote.stderr or "registry lookup failed").strip())
        remote_digest = remote.stdout.strip()
        return {
            "image": image,
            "current_digest": local_digest,
            "remote_digest": remote_digest,
            "update_available": bool(remote_digest and remote_digest != local_digest),
        }
