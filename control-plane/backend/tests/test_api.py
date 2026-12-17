from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.installer import ApplicationManager  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        db_path=tmp_path / "control.db",
        catalog_path=ROOT.parent / "catalog" / "apps.json",
        setup_token_path=tmp_path / "setup-token",
        setup_token_env="test-setup-token",
        host="127.0.0.1",
        port=8095,
        session_ttl_seconds=3600,
        secure_cookies=False,
        read_only=True,
        allow_install=False,
        backup_retention=5,
        ram_mb=16384,
        reserve_mb=4096,
        appdata_root=tmp_path / "apps",
        appdata_quota_gb=50,
        min_free_disk_gb=1,
        upgrade_pending=True,
        docker_host="tcp://127.0.0.1:23750",
        docker_api_version="v1.41",
    )


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def setup_admin(client: TestClient) -> str:
    response = client.post(
        "/api/auth/setup",
        json={
            "token": "test-setup-token",
            "username": "admin",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def test_frontend_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "HomeLab Control Plane" in response.text


def test_setup_and_catalog(client: TestClient) -> None:
    status = client.get("/api/auth/status").json()
    assert status["setup_required"] is True

    csrf = setup_admin(client)
    assert csrf

    apps = client.get("/api/apps")
    assert apps.status_code == 200
    payload = apps.json()
    assert payload["total"] >= 10
    assert any(app["id"] == "dozzle" for app in payload["apps"])


def test_catalog_requires_auth(client: TestClient) -> None:
    assert client.get("/api/apps").status_code == 401


def test_login_and_me(client: TestClient) -> None:
    setup_admin(client)
    client.post("/api/auth/logout")
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "correct-horse-battery"},
    )
    assert response.status_code == 200, response.text
    csrf = response.json()["csrf_token"]
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"
    assert me.json()["csrf_token"] == csrf


def test_read_only_install_is_blocked(client: TestClient) -> None:
    csrf = setup_admin(client)
    response = client.post(
        "/api/apps/dozzle/install",
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 400
    assert "disabled" in response.json()["detail"]


def test_heavy_apps_are_blocked_on_16gb(client: TestClient) -> None:
    setup_admin(client)
    apps = {item["id"]: item for item in client.get("/api/apps").json()["apps"]}
    assert apps["paperless-ngx"]["can_install"] is False
    assert "upgrade" in apps["paperless-ngx"]["install_blocked_reason"]


def test_multi_service_compose_payload(settings: Settings, tmp_path: Path) -> None:
    manager = ApplicationManager(settings)
    manager.apps_root = tmp_path / "apps"
    catalog = __import__("json").loads((ROOT.parent / "catalog" / "apps.json").read_text(encoding="utf-8"))
    app = next(item for item in catalog["apps"] if item["id"] == "paperless-ngx")
    payload = manager._compose_payload(app)
    assert set(payload["services"]) == {"main", "database", "redis", "gotenberg", "tika"}
    env = payload["services"]["main"]["environment"]
    assert env["PAPERLESS_DBPASS"]
    assert "__PAPERLESS_DB_PASSWORD__" not in env["PAPERLESS_DBPASS"]


def test_old_update_backups_are_pruned(settings: Settings, tmp_path: Path) -> None:
    manager = ApplicationManager(settings)
    manager.root = tmp_path / "control"
    backups = manager.root / "dozzle" / "backups"
    backups.mkdir(parents=True)
    for index in range(7):
        (backups / f"20260101-00000{index}").mkdir()
    manager._prune_backups("dozzle")
    remaining = sorted(path.name for path in backups.iterdir() if path.is_dir())
    assert len(remaining) == 5
    assert remaining[0].endswith("2")


FAKE_CONTAINERS = [
    {
        "id": "abc123def456",
        "name": "homelib-kiwix",
        "image": "ghcr.io/kiwix/kiwix-tools:latest",
        "state": "exited",
        "status": "Exited (0)",
        "ports": [],
        "labels": {},
        "project": None,
        "service": None,
        "managed": False,
    },
    {
        "id": "def456abc123",
        "name": "homelib-nginx",
        "image": "nginx:alpine",
        "state": "running",
        "status": "Up 3 hours",
        "ports": [],
        "labels": {},
        "project": None,
        "service": None,
        "managed": False,
    },
    {
        "id": "cafe12345678",
        "name": "homelab-app-dozzle",
        "image": "amir20/dozzle:v11.6.0",
        "state": "running",
        "status": "Up",
        "ports": [],
        "labels": {"homelab.control-plane": "true", "homelab.app-id": "dozzle"},
        "project": "homelab-app-dozzle",
        "service": "main",
        "managed": True,
    },
]


def test_container_actions_disabled_by_default(client: TestClient) -> None:
    csrf = setup_admin(client)
    response = client.post("/api/containers/homelib-kiwix/start", headers={"X-CSRF-Token": csrf})
    assert response.status_code == 403
    assert "disabled" in response.json()["detail"]


def test_container_action_start_stop_and_protection(settings: Settings) -> None:
    calls: list[tuple[str, str]] = []

    async def fake_containers() -> list[dict]:
        return [dict(item) for item in FAKE_CONTAINERS]

    async def fake_action(name: str, action: str) -> None:
        calls.append((name, action))

    enabled = replace(settings, allow_container_actions=True)
    with TestClient(create_app(enabled)) as client:
        csrf = setup_admin(client)
        client.app.state.docker.containers = fake_containers
        client.app.state.docker.container_action = fake_action

        listing = client.get("/api/containers").json()
        assert listing["allow_actions"] is True
        assert listing["protected"] == ["homelab-socket-proxy", "homelib-nginx"]
        by_name = {item["name"]: item for item in listing["containers"]}
        assert by_name["homelib-nginx"]["protected"] is True
        assert by_name["homelib-kiwix"]["protected"] is False
        assert by_name["homelab-app-dozzle"]["managed_app"] == "dozzle"

        response = client.post(
            "/api/containers/homelib-kiwix/start", headers={"X-CSRF-Token": csrf}
        )
        assert response.status_code == 200, response.text
        assert response.json() == {"ok": True, "action": "start", "container": "homelib-kiwix"}

        response = client.post(
            "/api/containers/homelib-nginx/stop", headers={"X-CSRF-Token": csrf}
        )
        assert response.status_code == 400
        assert "protected" in response.json()["detail"]

        response = client.post(
            "/api/containers/unknown-container/start", headers={"X-CSRF-Token": csrf}
        )
        assert response.status_code == 404

        assert calls == [("homelib-kiwix", "start")]


def test_appdata_dirs_are_accessible_for_container_users(settings: Settings, tmp_path: Path) -> None:
    manager = ApplicationManager(settings)
    manager.apps_root = tmp_path / "apps"
    catalog = __import__("json").loads(
        (ROOT.parent / "catalog" / "apps.json").read_text(encoding="utf-8")
    )
    app = next(item for item in catalog["apps"] if item["id"] == "gitea")
    manager._compose_payload(app)
    app_dir = manager.apps_root / "gitea"
    data_dir = app_dir / "data"
    assert app_dir.is_dir() and data_dir.is_dir()
    if __import__("os").name != "nt":
        assert app_dir.stat().st_mode & 0o777 == 0o755
        assert data_dir.stat().st_mode & 0o777 == 0o777


def test_single_service_catalog_supports_game_container_options(
    settings: Settings, tmp_path: Path
) -> None:
    manager = ApplicationManager(settings)
    manager.apps_root = tmp_path / "apps"
    volume = tmp_path / "server-data"
    app = {
        "id": "aska",
        "name": "ASKA Dedicated Server",
        "min_ram_mb": 2048,
        "disk_gb": 2,
        "images": [{"ref": "aska-server-wrapper:local", "role": "main"}],
        "install": {
            "container_name": "aska-server",
            "restart": "on-failure",
            "stop_grace_period": "90s",
            "cpus": 4.0,
            "mem_limit_mb": 8192,
            "cap_add": ["sys_nice"],
            "env_file": ["/etc/homelab-test.env"],
            "labels": {"homelab.game": "true"},
            "devices": ["/dev/ntsync"],
            "ports": [{"host": 27015, "container": 27015, "protocol": "udp"}],
            "volumes": [{"source": str(volume), "target": "/home/steam/aska_server"}],
            "environment": {"BEPINEX_ENABLED": "1"},
        },
    }
    service = manager._compose_payload(app)["services"]["main"]
    assert service["container_name"] == "aska-server"
    assert service["restart"] == "on-failure"
    assert service["stop_grace_period"] == "90s"
    assert service["mem_limit"] == "8192m"
    assert service["cap_add"] == ["sys_nice"]
    assert service["env_file"] == ["/etc/homelab-test.env"]
    assert service["ports"] == ["27015:27015/udp"]
    assert service["labels"]["homelab.game"] == "true"
    assert service["labels"]["homelab.app-id"] == "aska"
    assert service["devices"] == ["/dev/ntsync"]
    assert service["environment"]["BEPINEX_ENABLED"] == "1"
    assert service["volumes"] == [f"{volume}:/home/steam/aska_server"]
