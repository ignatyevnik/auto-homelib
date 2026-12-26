from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import time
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
        self.apps_root = settings.appdata_root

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

    def _compose_with_override(
        self,
        app_id: str,
        override: Path,
        args: list[str],
        *,
        timeout: int = 300,
    ) -> subprocess.CompletedProcess[str]:
        if not shutil.which("docker"):
            raise InstallError("docker CLI is not installed")
        try:
            return subprocess.run(
                [
                    "docker", "compose",
                    "-p", f"homelab-app-{app_id}",
                    "-f", str(self.compose_path(app_id)),
                    "-f", str(override),
                    *args,
                ],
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

    def _port_free(self, port: int, protocol: str = "tcp") -> bool:
        kind = socket.SOCK_DGRAM if protocol == "udp" else socket.SOCK_STREAM
        with socket.socket(socket.AF_INET, kind) as sock:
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

    def _substitute(self, value: Any, secrets_values: dict[str, str]) -> Any:
        if isinstance(value, dict):
            return {key: self._substitute(item, secrets_values) for key, item in value.items()}
        if isinstance(value, list):
            return [self._substitute(item, secrets_values) for item in value]
        if isinstance(value, str):
            for key, secret in secrets_values.items():
                value = value.replace(f"__{key}__", secret)
            return value
        return value

    def _service_spec(
        self,
        app: dict[str, Any],
        app_dir: Path,
        name: str,
        spec: dict[str, Any],
        secrets_values: dict[str, str],
        *,
        multi: bool,
    ) -> dict[str, Any]:
        volumes: list[str] = []
        for volume in spec.get("volumes", []):
            source = str(volume["source"])
            if not source.startswith("/"):
                source = str(app_dir / source)
            source_path = Path(source)
            if not source_path.exists():
                source_path.mkdir(parents=True, exist_ok=True)
                try:
                    # Контейнер может писать в том под произвольным UID
                    # (USER_UID/USER_GID в образе или entrypoint).
                    source_path.chmod(0o777)
                except OSError:
                    pass
            suffix = ":ro" if volume.get("read_only") else ""
            volumes.append(f"{source}:{volume['target']}{suffix}")

        service: dict[str, Any] = {
            "image": spec.get("image") or self._main_image(app),
            "container_name": spec.get(
                "container_name",
                f"homelab-app-{app['id']}-{name}" if multi else f"homelab-app-{app['id']}",
            ),
            "restart": spec.get("restart", "unless-stopped"),
            "ports": [
                f"{port['host']}:{port['container']}"
                + (f"/{port['protocol']}" if port.get("protocol") else "")
                for port in spec.get("ports", [])
            ],
            "volumes": volumes,
            "environment": self._substitute(spec.get("environment", {}), secrets_values),
            "labels": {
                "homelab.control-plane": "true",
                "homelab.app-id": app["id"],
                "homelab.app-name": app["name"],
                **{
                    str(key): str(value)
                    for key, value in (spec.get("labels") or {}).items()
                },
            },
            "logging": {
                "driver": "json-file",
                "options": {"max-size": "10m", "max-file": "3"},
            },
        }
        if spec.get("command"):
            service["command"] = spec["command"]
        if spec.get("healthcheck"):
            service["healthcheck"] = spec["healthcheck"]
        if spec.get("depends_on"):
            service["depends_on"] = spec["depends_on"]
        if spec.get("stop_grace_period"):
            service["stop_grace_period"] = spec["stop_grace_period"]
        if spec.get("devices"):
            service["devices"] = spec["devices"]
        if spec.get("cap_add"):
            service["cap_add"] = spec["cap_add"]
        if spec.get("gpus"):
            service["gpus"] = spec["gpus"]
        if spec.get("env_file"):
            env_files = spec["env_file"]
            if isinstance(env_files, str):
                env_files = [env_files]
            service["env_file"] = [str(path) for path in env_files]
        memory_mb = int(spec.get("mem_limit_mb", app.get("min_ram_mb", 256) if not multi else 256))
        service["mem_limit"] = f"{memory_mb}m"
        service["cpus"] = float(spec.get("cpus", 1.0))
        return service

    def _compose_payload(self, app: dict[str, Any]) -> dict[str, Any]:
        install = app.get("install")
        if not isinstance(install, dict):
            raise InstallError(f"app {app['id']} is not installable yet")

        app_id = app["id"]
        app_dir = self.apps_root / app_id
        app_dir.mkdir(parents=True, exist_ok=True)
        # Панель работает с UMask=0077, поэтому новые каталоги получаются 0700.
        # Контейнеры, которые ходят в /data не от root (gitea, paperless и т.п.),
        # не могут даже пройти внутрь — даём обход каталогов.
        for directory in (self.apps_root, app_dir):
            try:
                directory.chmod(0o755)
            except OSError:
                pass
        secret_values = {
            key: secrets.token_urlsafe(24)
            for key in install.get("secrets", [])
        }

        if "services" in install:
            specs = install["services"]
            if not isinstance(specs, dict) or not specs:
                raise InstallError(f"app {app_id} has no services")
            services = {
                name: self._service_spec(app, app_dir, name, spec, secret_values, multi=True)
                for name, spec in specs.items()
            }
        else:
            specs = {
                "main": {
                    key: install.get(key)
                    for key in (
                        "volumes", "ports", "environment", "command",
                        "healthcheck", "cpus", "labels", "devices",
                        "container_name", "restart", "stop_grace_period",
                        "mem_limit_mb", "cap_add", "gpus", "env_file",
                    )
                    if install.get(key) is not None
                }
            }
            services = {
                "main": self._service_spec(app, app_dir, "main", specs["main"], secret_values, multi=False)
            }

        return {
            "name": f"homelab-app-{app_id}",
            "services": services,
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
        install_spec = app["install"]
        requested_ports: list[dict[str, Any]] = []
        if "services" in install_spec:
            for service in install_spec["services"].values():
                requested_ports.extend(service.get("ports", []))
        else:
            requested_ports.extend(install_spec.get("ports", []))
        for port in requested_ports:
            if not self._port_free(int(port["host"]), str(port.get("protocol", "tcp"))):
                raise InstallError(f"host port {port['host']} is already in use")

        self.apps_root.mkdir(parents=True, exist_ok=True)
        app_dir = self.apps_root / app_id
        current_bytes = self._dir_size(app_dir)
        requested_bytes = int(app.get("disk_gb", 0)) * 1024**3
        if current_bytes + requested_bytes > self.settings.appdata_quota_gb * 1024**3:
            raise InstallError(
                f"appdata quota exceeded: {self.settings.appdata_quota_gb} GB per app"
            )
        try:
            free = shutil.disk_usage(self.apps_root).free
            if free < self.settings.min_free_disk_gb * 1024**3:
                raise InstallError("not enough free disk for a safe install")
        except OSError as exc:
            raise InstallError(f"cannot check free disk: {exc}") from exc

        payload = self._compose_payload(app)
        path = self.compose_path(app_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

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

    def _image_digest(self, image: str) -> str:
        result = self._docker(["image", "inspect", "--format", "{{index .RepoDigests 0}}", image])
        if result.returncode != 0:
            raise InstallError((result.stderr or "cannot inspect image").strip())
        ref = result.stdout.strip()
        return ref.split("@", 1)[1] if "@" in ref else ref

    def _backup_compose(self, app_id: str, old_digest: str) -> Path:
        source = self.compose_path(app_id)
        backup_dir = self.root / app_id / "backups" / utc_now().replace(":", "").replace("+", "_")
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, backup_dir / "compose.json")
        payload = json.loads(source.read_text(encoding="utf-8"))
        image = payload["services"]["main"].get("image", "")
        if "@" in image:
            image = image.split("@", 1)[0]
        payload["services"]["main"]["image"] = f"{image}@{old_digest}"
        (backup_dir / "compose.rollback.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._prune_backups(app_id)
        return backup_dir

    def _prune_backups(self, app_id: str) -> None:
        backups_root = self.root / app_id / "backups"
        if not backups_root.exists():
            return
        backups = sorted(
            (path for path in backups_root.iterdir() if path.is_dir()),
            key=lambda path: path.name,
        )
        keep = max(1, self.settings.backup_retention)
        for old in backups[:-keep]:
            shutil.rmtree(old, ignore_errors=True)

    def _dir_size(self, path: Path) -> int:
        total = 0
        if not path.exists():
            return 0
        for root, _, files in os.walk(path):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return total

    def usage(self, connection: sqlite3.Connection) -> dict[str, Any]:
        apps: list[dict[str, Any]] = []
        rows = connection.execute("SELECT id FROM apps WHERE installed = 1 ORDER BY id").fetchall()
        used = 0
        for row in rows:
            size = self._dir_size(self.apps_root / row["id"])
            used += size
            apps.append({"id": row["id"], "bytes": size})
        try:
            disk = shutil.disk_usage(self.apps_root)
            free = disk.free
            total = disk.total
        except OSError:
            free = 0
            total = 0
        return {
            "apps": apps,
            "used_bytes": used,
            "free_bytes": free,
            "total_bytes": total,
            "quota_gb": self.settings.appdata_quota_gb,
            "quota_bytes": self.settings.appdata_quota_gb * 1024**3,
        }

    def cleanup(self, connection: sqlite3.Connection, app_id: str) -> dict[str, Any]:
        row = connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
        if not row or not row["installed"]:
            raise InstallError("app is not installed")
        before = self._dir_size(self.root / app_id / "backups")
        self._prune_backups(app_id)
        after = self._dir_size(self.root / app_id / "backups")
        log_event(connection, "cleanup", f"cleaned backups for {app_id}", app_id=app_id)
        return {"app_id": app_id, "freed_bytes": max(0, before - after)}

    def remove(self, connection: sqlite3.Connection, app_id: str) -> dict[str, Any]:
        """Remove an installed app's containers; keep images and appdata."""
        if not (self.settings.allow_install or self.settings.allow_container_actions):
            raise InstallError("removal is disabled (CONTROL_PLANE_ALLOW_INSTALL=false)")
        row = connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
        if not row or not row["installed"]:
            raise InstallError("app is not installed")
        # `compose down` without --rmi/--volumes removes containers and the
        # project network, but keeps images and all bind-mounted appdata.
        result = self._compose(app_id, ["down"], timeout=180)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "compose down failed")[-1000:]
            log_event(connection, "remove_failed", detail, app_id=app_id, level="error")
            raise InstallError(detail)
        connection.execute(
            "UPDATE apps SET installed = 0, enabled = 0, autostart = 0, "
            "state = 'not_installed', updated_at = ? WHERE id = ?",
            (utc_now(), app_id),
        )
        connection.commit()
        log_event(connection, "remove", f"removed containers for {app_id}", app_id=app_id)
        return {"app_id": app_id, "images_kept": True, "data_kept": True}

    def _wait_healthy(self, app_id: str, timeout: int = 25) -> bool:
        name = f"homelab-app-{app_id}"
        for _ in range(timeout):
            result = self._docker([
                "inspect",
                "--format",
                "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}",
                name,
            ])
            if result.returncode == 0:
                status_value = result.stdout.strip()
                status_part, _, health = status_value.partition("|")
                if status_part == "running" and health in {"", "healthy"}:
                    return True
                if status_part in {"exited", "dead"}:
                    return False
            time.sleep(1)
        return False

    def apply_update(self, connection: sqlite3.Connection, app: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.allow_install:
            raise InstallError("updates are disabled (CONTROL_PLANE_ALLOW_INSTALL=false)")
        check = self.check_update(app)
        if not check["update_available"]:
            return {**check, "updated": False}

        app_id = app["id"]
        image = check["image"]
        old_digest = check["current_digest"]
        backup_dir = self._backup_compose(app_id, old_digest)
        log_event(connection, "update_started", f"updating {app_id}", app_id=app_id, meta=check)

        pull = self._docker(["pull", image], timeout=600)
        if pull.returncode != 0:
            detail = (pull.stderr or pull.stdout or "pull failed")[-1200:]
            log_event(connection, "update_failed", detail, app_id=app_id, level="error")
            raise InstallError(detail)

        result = self._compose(app_id, ["up", "-d", "--force-recreate"], timeout=600)
        if result.returncode != 0 or not self._wait_healthy(app_id):
            detail = (result.stderr or result.stdout or "healthcheck failed")[-1200:]
            log_event(
                connection,
                "update_failed",
                detail,
                app_id=app_id,
                level="error",
                meta={"backup": str(backup_dir)},
            )
            rollback = self._compose_with_override(
                app_id,
                backup_dir / "compose.rollback.json",
                ["up", "-d", "--force-recreate"],
                timeout=600,
            )
            if rollback.returncode == 0:
                log_event(connection, "update_rolled_back", f"rolled back {app_id}", app_id=app_id)
            raise InstallError(f"update failed and was rolled back: {detail}")

        connection.execute(
            "UPDATE apps SET state = 'running', updated_at = ? WHERE id = ?",
            (utc_now(), app_id),
        )
        connection.commit()
        log_event(connection, "update_finished", f"updated {app_id}", app_id=app_id)
        return {**check, "updated": True, "backup": str(backup_dir)}
