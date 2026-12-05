from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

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

    async def version(self) -> dict[str, Any]:
        return await self._get("/version")

    async def containers(self) -> list[dict[str, Any]]:
        version = self.settings.docker_api_version
        payload = await self._get(f"/{version}/containers/json?all=1")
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
                }
            )
        result.sort(key=lambda container: container["name"])
        return result
