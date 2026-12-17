from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .config import Settings


class DockerUnavailable(RuntimeError):
    pass


class DockerClient:
    """Small read-only Docker API client for the observation mode."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._transport: httpx.AsyncBaseTransport | None = None
        self._base_url = ""

        host = settings.docker_host
        parsed = urlparse(host)
        if parsed.scheme == "unix":
            socket_path = parsed.path or "/var/run/docker.sock"
            self._transport = httpx.AsyncHTTPTransport(uds=socket_path)
            self._base_url = "http://docker"
        elif parsed.scheme in {"tcp", "http", "https"}:
            scheme = "https" if parsed.scheme == "https" else "http"
            self._base_url = f"{scheme}://{parsed.hostname}:{parsed.port or 2375}"
        else:
            raise DockerUnavailable(f"unsupported DOCKER_HOST: {host}")

    async def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            transport=self._transport,
            timeout=httpx.Timeout(4.0, connect=2.0),
        )

    async def _get(self, path: str) -> Any:
        try:
            async with await self._client() as client:
                response = await client.get(path)
        except httpx.HTTPError as exc:
            raise DockerUnavailable(str(exc)) from exc
        if response.status_code >= 400:
            raise DockerUnavailable(f"Docker API {path}: HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise DockerUnavailable("Docker API returned invalid JSON") from exc

    def _api_prefix(self) -> str:
        version = self.settings.docker_api_version.strip()
        return f"/{version}" if version else ""

    async def container_action(self, container_id: str, action: str) -> None:
        """start / stop / restart a single container through the socket proxy."""
        if action not in {"start", "stop", "restart"}:
            raise ValueError(f"unsupported container action: {action}")
        path = f"{self._api_prefix()}/containers/{quote(container_id, safe='')}/{action}"
        if action in {"stop", "restart"}:
            path += "?t=20"
        try:
            async with await self._client() as client:
                response = await client.post(path)
        except httpx.HTTPError as exc:
            raise DockerUnavailable(str(exc)) from exc
        if response.status_code >= 400:
            raise DockerUnavailable(
                f"Docker {action} {container_id}: HTTP {response.status_code}"
            )

    async def version(self) -> dict[str, Any]:
        return await self._get("/version")

    async def containers(self) -> list[dict[str, Any]]:
        payload = await self._get(f"{self._api_prefix()}/containers/json?all=1")
        if not isinstance(payload, list):
            raise DockerUnavailable("Docker API containers response is not a list")
        result: list[dict[str, Any]] = []
        for item in payload:
            labels = item.get("Labels") or {}
            result.append(
                {
                    "id": item.get("Id", "")[:12],
                    "name": (item.get("Names") or [""])[0].lstrip("/"),
                    "image": item.get("Image", ""),
                    "state": item.get("State", ""),
                    "status": item.get("Status", ""),
                    "created": item.get("Created"),
                    "ports": item.get("Ports") or [],
                    "labels": labels,
                    "project": labels.get("com.docker.compose.project"),
                    "service": labels.get("com.docker.compose.service"),
                    "managed": labels.get("homelab.control-plane") == "true",
                }
            )
        result.sort(key=lambda container: container["name"])
        return result

    async def logs(self, container_id: str, tail: int = 200) -> str:
        tail = max(10, min(tail, 1000))
        path = (
            f"{self._api_prefix()}/containers/"
            f"{quote(container_id, safe='')}/logs"
            f"?stdout=1&stderr=1&timestamps=1&tail={tail}"
        )
        try:
            async with await self._client() as client:
                response = await client.get(path)
        except httpx.HTTPError as exc:
            raise DockerUnavailable(str(exc)) from exc
        if response.status_code >= 400:
            raise DockerUnavailable(f"Docker logs: HTTP {response.status_code}")
        content = response.content
        if len(content) >= 8 and content[0] in (0, 1, 2):
            # Docker multiplexed stream: 8-byte header + payload.
            chunks: list[bytes] = []
            position = 0
            while position + 8 <= len(content):
                size = int.from_bytes(content[position + 4:position + 8], "big")
                start = position + 8
                end = start + size
                chunks.append(content[start:end])
                position = end
            if chunks:
                content = b"".join(chunks)
        return content.decode("utf-8", errors="replace")
