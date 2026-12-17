#!/usr/bin/env python3
"""Small host-side API for the HomeLab dashboard.

Runs on the host (systemd), not in Docker, so it can see nvidia-smi and all
mounted disks. Exposes GET /api/hardware, GET /api/games, GET /api/search and
GET /api/health on port 8089.

No external dependencies: Python 3 standard library only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("HARDWARE_API_PORT", "8089"))
SEARCH_DB = os.environ.get("SEARCH_DB", "/mnt/hdd2/docker/search/search.db")
DISK_MOUNTS = ("/", "/mnt/hdd1", "/mnt/hdd2")

# Игровые серверы: контейнеры с label homelab.game=true или с этими именами.
GAME_CONTAINER_NAMES = ("aska-server", "valheim-server")
GAME_CACHE_SECONDS = 5.0
_game_cache: dict[str, Any] = {"at": 0.0, "payload": None}
_game_lock = threading.Lock()


def run(command: list[str], timeout: int = 4) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def run_combined(command: list[str], timeout: int = 4) -> str:
    """Like run(), but keep stderr too (docker logs may use either stream)."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return ""
    return ((result.stdout or "") + "\n" + (result.stderr or "")).strip()


def cpu_info() -> dict[str, Any]:
    model = ""
    lscpu_lines = run(["lscpu"]).splitlines()
    for line in lscpu_lines:
        if line.lower().startswith("model name:"):
            model = line.split(":", 1)[1].strip()
            break
    if not model:
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if line.lower().startswith("model name"):
                        model = line.split(":", 1)[1].strip()
                        break
        except OSError:
            pass

    current_mhz: list[float] = []
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.lower().startswith("cpu mhz"):
                    try:
                        current_mhz.append(float(line.split(":", 1)[1].strip()))
                    except (IndexError, ValueError):
                        pass
    except OSError:
        pass

    max_mhz: float | None = None
    min_mhz: float | None = None
    for line in lscpu_lines:
        lowered = line.lower()
        if lowered.startswith("cpu max mhz:"):
            try:
                max_mhz = float(line.split(":", 1)[1].strip())
            except (IndexError, ValueError):
                pass
        elif lowered.startswith("cpu min mhz:"):
            try:
                min_mhz = float(line.split(":", 1)[1].strip())
            except (IndexError, ValueError):
                pass

    frequency_mhz = round(sum(current_mhz) / len(current_mhz), 0) if current_mhz else None
    return {
        "model": model or "—",
        "cores": os.cpu_count() or 0,
        "frequency_mhz": frequency_mhz,
        "frequency_ghz": round(frequency_mhz / 1000, 2) if frequency_mhz else None,
        "max_frequency_mhz": round(max_mhz, 0) if max_mhz else None,
        "max_frequency_ghz": round(max_mhz / 1000, 2) if max_mhz else None,
        "min_frequency_mhz": round(min_mhz, 0) if min_mhz else None,
    }


def gpu_info() -> dict[str, Any] | None:
    fields = "name,memory.total,memory.used,utilization.gpu,temperature.gpu"
    output = run([
        "nvidia-smi",
        f"--query-gpu={fields}",
        "--format=csv,noheader,nounits",
    ])
    if not output:
        return None

    first = output.splitlines()[0]
    parts = [part.strip() for part in first.split(",")]
    if len(parts) < 5:
        return None

    name = parts[0] or "NVIDIA GPU"

    def number(value: str) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    total_mib = number(parts[1])
    used_mib = number(parts[2])
    utilization = number(parts[3])
    temperature = number(parts[4])

    memory_total = f"{total_mib / 1024:.1f} GB" if total_mib else None
    memory_percent = None
    if total_mib and used_mib is not None and total_mib > 0:
        memory_percent = round(used_mib / total_mib * 100, 1)

    return {
        "name": name,
        "memory": memory_total,
        "memory_used_percent": memory_percent,
        "utilization": utilization,
        "temperature": temperature,
    }


def disk_info() -> list[dict[str, Any]]:
    disks: list[dict[str, Any]] = []
    for mount in DISK_MOUNTS:
        if mount != "/" and not os.path.ismount(mount):
            continue
        try:
            usage = shutil.disk_usage(mount)
        except OSError:
            continue
        if usage.total <= 0:
            continue
        disks.append({
            "mnt_point": mount,
            "device_name": mount,
            "fs_type": "",
            "size": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": round(usage.used / usage.total * 100, 1),
        })
    return disks


def search_places(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search the local OSM address/place index built from russia.osm.pbf."""
    query = query.strip()
    if not query or not os.path.exists(SEARCH_DB):
        return []

    tokens = re.findall(r"[\w\-]+", query, flags=re.UNICODE)
    if not tokens:
        return []
    limit = max(1, min(limit, 20))
    fts_query = " ".join(f"{token}*" for token in tokens)

    try:
        connection = sqlite3.connect(f"file:{SEARCH_DB}?mode=ro", uri=True, timeout=2)
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(
                """
                SELECT p.label, p.name, p.street, p.house, p.city, p.lat, p.lon, p.kind
                FROM places_fts f
                JOIN places p ON p.id = f.rowid
                WHERE places_fts MATCH ?
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = connection.execute(
                """
                SELECT label, name, street, house, city, lat, lon, kind
                FROM places
                WHERE label LIKE ?
                LIMIT ?
                """,
                (f"%{query}%", limit),
            ).fetchall()
        if not rows:
            rows = connection.execute(
                """
                SELECT label, name, street, house, city, lat, lon, kind
                FROM places
                WHERE label LIKE ?
                LIMIT ?
                """,
                (f"%{query}%", limit),
            ).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        print(f"search error: {exc}", flush=True)
        return []


def docker_game_containers() -> list[dict[str, str]]:
    output = run(
        ["docker", "ps", "--format", '{{.Names}}\t{{.Image}}\t{{.Label "homelab.game"}}'],
        timeout=5,
    )
    games: list[dict[str, str]] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, image, label = parts[0], parts[1], parts[2]
        if label == "true" or name in GAME_CONTAINER_NAMES:
            games.append({"container": name, "image": image})
    return games


def docker_udp_ports(container: str) -> list[int]:
    output = run(
        ["docker", "inspect", container, "--format", "{{json .NetworkSettings.Ports}}"],
        timeout=5,
    )
    if not output:
        return []
    try:
        ports = json.loads(output)
    except ValueError:
        return []
    result: set[int] = set()
    for key, bindings in (ports or {}).items():
        if not str(key).endswith("/udp") or not bindings:
            continue
        for binding in bindings:
            try:
                result.add(int(binding.get("HostPort")))
            except (TypeError, ValueError):
                continue
    return sorted(result)


def docker_mount_source(container: str, destination: str) -> str | None:
    output = run(
        ["docker", "inspect", container, "--format", "{{json .Mounts}}"],
        timeout=5,
    )
    if not output:
        return None
    try:
        mounts = json.loads(output)
    except ValueError:
        return None
    for mount in mounts or []:
        if mount.get("Destination") == destination and mount.get("Source"):
            return str(mount["Source"])
    return None


def read_aska_properties(server_dir: str) -> dict[str, str]:
    path = os.path.join(server_dir, "server.properties.docker.txt")
    props: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped or stripped.startswith("//") or stripped.startswith("#"):
                    continue
                if "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                props[key.strip().lower()] = value.strip()
    except OSError:
        return {}
    return props


def aska_session_state(server_dir: str) -> str:
    path = os.path.join(server_dir, "logs", "aska_game_output.log")
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 200_000))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return "unknown"
    for line in reversed(text.splitlines()):
        lowered = line.strip().lower()
        if "the session is now open" in lowered:
            return "open"
        if (
            "server will be restarting" in lowered
            or "disconnected with reason" in lowered
            or "disconnected from chat" in lowered
        ):
            return "restarting"
    return "starting"


def read_aska_weather_day(saves_dir: str) -> int | None:
    meta = os.path.join(saves_dir, "meta")
    session = None
    try:
        with open(meta, encoding="utf-8", errors="replace") as handle:
            match = re.search(r'name="session">([^<]+)<', handle.read())
        if match:
            session = match.group(1).strip()
    except OSError:
        pass

    def weather_day(path: str) -> int | None:
        try:
            with open(path, "rb") as handle:
                data = handle.read(4096)
        except OSError:
            return None
        marker = b"\x03\x01\x00"
        offset = data.find(marker, 7)
        if offset < 0 or len(data) < offset + 7:
            return None
        value = struct.unpack_from("<i", data, offset + 3)[0]
        return value if 0 <= value <= 1_000_000 else None

    if session:
        day = weather_day(os.path.join(saves_dir, f"savegame_{session}", "weather"))
        if day is not None:
            return day
    try:
        candidates = [
            os.path.join(saves_dir, name, "weather")
            for name in os.listdir(saves_dir)
            if name.startswith("savegame_")
        ]
    except OSError:
        return None
    candidates.sort(key=lambda path: os.path.getmtime(path) if os.path.exists(path) else 0, reverse=True)
    for path in candidates:
        day = weather_day(path)
        if day is not None:
            return day
    return None


def aska_online_players(server_dir: str) -> int | None:
    if not server_dir:
        return None
    path = os.path.join(server_dir, "logs", "aska_game_output.log")
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 2_000_000))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return None
    active: set[str] = set()
    pattern = re.compile(r"^(.+?)\s+(connected|disconnected)!\s*$", re.IGNORECASE)
    for line in text.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        name = match.group(1).strip()
        action = match.group(2).lower()
        if not name or "chat" in name.lower() or "steam" in name.lower():
            continue
        if action == "connected":
            active.add(name)
        else:
            active.discard(name)
    return len(active)


def valheim_day(container: str) -> int | None:
    config_dir = docker_mount_source(container, "/config")
    if not config_dir:
        return None
    try:
        with open(os.path.join(config_dir, "valheim-day.txt"), encoding="utf-8") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return None


def docker_container_env(container: str) -> dict[str, str]:
    output = run(
        ["docker", "inspect", container, "--format", "{{json .Config.Env}}"],
        timeout=5,
    )
    if not output:
        return {}
    try:
        entries = json.loads(output)
    except ValueError:
        return {}
    env: dict[str, str] = {}
    for entry in entries or []:
        if not isinstance(entry, str) or "=" not in entry:
            continue
        key, value = entry.split("=", 1)
        env[key] = value
    return env


def read_valheim_mods_notice(container: str) -> dict[str, Any] | None:
    config_dir = docker_mount_source(container, "/config")
    if not config_dir:
        return None
    path = os.path.join(config_dir, "bepinex", ".mods-notice.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None

    def as_int(key: str) -> int:
        try:
            return int(data.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    items: list[dict[str, Any]] = []
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "name": item.get("name"),
                "action": item.get("action"),
                "installed_version": item.get("installed_version"),
                "latest_version": item.get("latest_version"),
                "description": item.get("description"),
            }
        )
    return {
        "generated_at": data.get("generated_at") or None,
        "total": as_int("total"),
        "installed": as_int("installed"),
        "pending": as_int("pending"),
        "updates": as_int("updates"),
        "installs": as_int("installs"),
        "errors": as_int("errors"),
        "local_plugins": as_int("local_plugins"),
        "confirmation_required": bool(data.get("confirmation_required")),
        "auto_apply": bool(data.get("auto_apply", False)),
        "error_messages": [
            str(message) for message in (data.get("error_messages") or [])[:10]
        ],
        "items": items[:50],
    }


def valheim_session_state(container: str) -> str:
    output = run_combined(["docker", "logs", "--tail", "200", container], timeout=6)
    if not output:
        return "unknown"
    for line in reversed(output.splitlines()):
        lowered = line.strip().lower()
        if any(
            marker in lowered
            for marker in (
                "game server connected",
                "game server is ready",
                "server started",
            )
        ):
            return "open"
        if "loading world" in lowered or "starting server" in lowered:
            return "starting"
    return "unknown"


def _env_int(env: dict[str, str], key: str) -> int | None:
    try:
        return int(env[key]) if env.get(key) else None
    except ValueError:
        return None


def valheim_mods_notices() -> list[dict[str, Any]]:
    """Notices from the Valheim container even while it is stopped."""
    output = run(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.State}}"],
        timeout=5,
    )
    notices: list[dict[str, Any]] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, image, state = parts[0], parts[1], parts[2]
        if "valheim" not in f"{name} {image}".lower():
            continue
        mods = read_valheim_mods_notice(name)
        if mods is None:
            continue
        notices.append({
            "game": "Valheim",
            "container": name,
            "state": state,
            "mods": mods,
        })
    return notices


def installed_apps() -> list[dict[str, Any]]:
    """Web applications installed through Control Plane (with a published TCP port)."""
    output = run(
        [
            "docker", "ps", "-a",
            "--filter", "label=homelab.app-id",
            "--format",
            '{{.Names}}\t{{.Label "homelab.app-id"}}\t{{.Label "homelab.app-name"}}\t{{.State}}',
        ],
        timeout=5,
    )
    apps: list[dict[str, Any]] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        name, app_id, app_name, state = parts[0], parts[1], parts[2], parts[3]
        if not app_id:
            continue
        bindings_raw = run(
            ["docker", "inspect", name, "--format", "{{json .HostConfig.PortBindings}}"],
            timeout=5,
        )
        if not bindings_raw:
            continue
        try:
            bindings = json.loads(bindings_raw) or {}
        except ValueError:
            continue
        web_ports: list[tuple[int, int]] = []
        for container_port, values in bindings.items():
            if not str(container_port).endswith("/tcp") or not values:
                continue
            try:
                container_number = int(str(container_port).split("/", 1)[0])
            except ValueError:
                continue
            if container_number == 22:
                continue
            for binding in values:
                try:
                    host_port = int(binding.get("HostPort"))
                except (TypeError, ValueError):
                    continue
                web_ports.append((container_number, host_port))
        if not web_ports:
            continue
        web_ports.sort()
        apps.append(
            {
                "id": app_id,
                "name": app_name or app_id,
                "container": name,
                "port": web_ports[0][1],
                "running": state == "running",
            }
        )
    apps.sort(key=lambda app: str(app["name"]).lower())
    return apps


def _read_cstring(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        raise ValueError("unterminated string")
    return data[offset:end].decode("utf-8", "replace"), end + 1


def a2s_info(host: str, port: int, timeout: float = 0.8) -> dict[str, Any] | None:
    """Steam A2S_INFO query (Source Engine protocol) over UDP."""
    request = b"\xff\xff\xff\xffTSource Engine Query\x00"
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(request, (host, port))
        data, _ = sock.recvfrom(4096)
        if len(data) > 5 and data[4] == 0x41:  # challenge
            sock.sendto(request + data[5:9], (host, port))
            data, _ = sock.recvfrom(4096)
        if len(data) < 7 or data[4] != 0x49:
            return None
        offset = 6
        server_name, offset = _read_cstring(data, offset)
        map_name, offset = _read_cstring(data, offset)
        _folder, offset = _read_cstring(data, offset)
        game, offset = _read_cstring(data, offset)
        app_id = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        players = data[offset]
        max_players = data[offset + 1]
        bots = data[offset + 2] if len(data) > offset + 2 else 0
        return {
            "server_name": server_name,
            "map": map_name,
            "game": game,
            "app_id": app_id,
            "players": players,
            "max_players": max_players,
            "bots": bots,
        }
    except (OSError, ValueError, struct.error, IndexError):
        return None
    finally:
        sock.close()


def game_servers() -> list[dict[str, Any]]:
    games: list[dict[str, Any]] = []
    for container in docker_game_containers():
        ports = docker_udp_ports(container["container"])
        info = None
        query_port = None
        for port in ports:
            info = a2s_info("127.0.0.1", port, timeout=0.8)
            if info:
                query_port = port
                break
        server_dir = docker_mount_source(container["container"], "/home/steam/aska_server")
        props = read_aska_properties(server_dir) if server_dir else {}
        session = aska_session_state(server_dir) if server_dir else "unknown"
        label = container["container"].replace("-server", "").replace("-", " ").title()
        container_identity = f"{container['container']} {container['image']}".lower()

        if "valheim" in container_identity:
            env = docker_container_env(container["container"])
            server_name = env.get("SERVER_NAME", "").strip()
            world_name = env.get("WORLD_NAME", "").strip()
            env_port = _env_int(env, "SERVER_PORT")
            port = ports[0] if ports else env_port
            games.append(
                {
                    "container": container["container"],
                    "image": container["image"],
                    "kind": "valheim",
                    "icon": "🌲",
                    "name": (info or {}).get("server_name") or server_name or "Valheim",
                    "display_name": server_name or None,
                    "server_name": server_name or None,
                    "world_name": world_name or None,
                    "port": port,
                    "query_port": query_port
                    or (env_port + 1 if env_port else None),
                    "players": (info or {}).get("players"),
                    "max_players": (info or {}).get("max_players"),
                    "map": (info or {}).get("map"),
                    "online": info is not None,
                    "session": "open" if info is not None else valheim_session_state(container["container"]),
                    "save_id": None,
                    "day": valheim_day(container["container"]),
                    "mods": read_valheim_mods_notice(container["container"]),
                }
            )
            continue

        display_name = props.get("display name", "")
        try:
            prop_max_players = int(props["max players"]) if props.get("max players") else None
        except ValueError:
            prop_max_players = None
        try:
            prop_port = int(props["steam game port"]) if props.get("steam game port") else None
        except ValueError:
            prop_port = None
        try:
            prop_query_port = int(props["steam query port"]) if props.get("steam query port") else None
        except ValueError:
            prop_query_port = None
        aska_players = aska_online_players(server_dir)
        saves_dir = docker_mount_source(container["container"], "/aska-saves")
        aska_day = read_aska_weather_day(saves_dir) if saves_dir else None
        games.append(
            {
                "container": container["container"],
                "image": container["image"],
                "kind": "aska",
                "icon": "🎮",
                "name": (info or {}).get("server_name") or display_name or label,
                "display_name": display_name or None,
                "server_name": props.get("server name") or None,
                "port": ports[0] if ports else prop_port,
                "query_port": query_port or prop_query_port,
                "players": (info or {}).get("players")
                if (info or {}).get("players") is not None
                else aska_players,
                "max_players": (info or {}).get("max_players") or prop_max_players,
                "map": (info or {}).get("map"),
                "online": info is not None,
                "session": session,
                "save_id": props.get("save id") or None,
                "day": aska_day,
            }
        )
    return games


def game_servers_cached() -> dict[str, Any]:
    now = time.monotonic()
    with _game_lock:
        payload = _game_cache["payload"]
        if payload is not None and now - _game_cache["at"] < GAME_CACHE_SECONDS:
            return payload
    payload = {
        "games": game_servers(),
        "mods_notices": valheim_mods_notices(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    with _game_lock:
        _game_cache["at"] = now
        _game_cache["payload"] = payload
    return payload


class Handler(BaseHTTPRequestHandler):
    server_version = "HomeLabHardware/1.0"

    def _headers(self, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _send(self, payload: Any, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._headers(code)
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._headers(204)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._send({"status": "ok"})
            return

        if parsed.path.rstrip("/") == "/api/search":
            params = parse_qs(parsed.query)
            query = (params.get("q") or [""])[0]
            try:
                limit = int((params.get("limit") or ["10"])[0])
            except (TypeError, ValueError):
                limit = 10
            self._send({"query": query, "results": search_places(query, limit)})
            return

        if parsed.path.rstrip("/") == "/api/hardware":
            self._send({
                "cpu": cpu_info(),
                "gpu": gpu_info(),
                "disks": disk_info(),
                "generated_at": datetime.now(timezone.utc).isoformat(),
            })
            return

        if parsed.path.rstrip("/") == "/api/games":
            self._send(game_servers_cached())
            return

        if parsed.path.rstrip("/") == "/api/apps":
            self._send({
                "apps": installed_apps(),
                "generated_at": datetime.now(timezone.utc).isoformat(),
            })
            return

        self._send({"error": "not found"}, 404)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep journald readable; one line per request.
        print(f"{self.address_string()} - {fmt % args}", flush=True)


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"hardware-api listening on 0.0.0.0:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
