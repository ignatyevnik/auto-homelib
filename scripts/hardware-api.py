#!/usr/bin/env python3
"""Small host-side API for the HomeLab dashboard.

Runs on the host (systemd), not in Docker, so it can see nvidia-smi and all
mounted disks. Exposes GET /api/hardware and GET /api/health on port 8089.

No external dependencies: Python 3 standard library only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("HARDWARE_API_PORT", "8089"))
SEARCH_DB = os.environ.get("SEARCH_DB", "/mnt/hdd2/docker/search/search.db")
DISK_MOUNTS = ("/", "/mnt/hdd1", "/mnt/hdd2")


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
