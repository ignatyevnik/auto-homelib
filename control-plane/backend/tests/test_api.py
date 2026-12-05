from __future__ import annotations

import sys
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
