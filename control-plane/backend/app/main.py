from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import (
    COOKIE_NAME,
    LoginRateLimiter,
    create_session,
    create_user,
    delete_session,
    find_user,
    get_session,
    setup_token,
    user_count,
    verify_password,
    verify_setup_token,
)
from .catalog import CatalogError, load_catalog, public_app, search_apps
from .config import Settings, load_settings
from .db import connect, init_db, log_event, utc_now
from .docker_api import DockerClient, DockerUnavailable
from .installer import ApplicationManager, InstallError


class SetupRequest(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=10, max_length=256)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init_db(settings)
        setup_token(settings)
        try:
            app.state.catalog = load_catalog(settings)
        except CatalogError as exc:
            raise RuntimeError(str(exc)) from exc
        app.state.settings = settings
        app.state.rate_limiter = LoginRateLimiter()
        app.state.docker = DockerClient(settings)
        app.state.manager = ApplicationManager(settings)
        connection = connect(settings)
        try:
            log_event(connection, "panel_started", f"control panel started; read_only={settings.read_only}")
        finally:
            connection.close()

        if settings.allow_install:
            def autostart_worker() -> None:
                worker_connection = connect(settings)
                try:
                    app.state.manager.autostart(worker_connection, app.state.catalog)
                except Exception as exc:  # noqa: BLE001 - background startup must not crash the panel
                    log_event(worker_connection, "autostart_error", str(exc), level="error")
                finally:
                    worker_connection.close()

            threading.Thread(target=autostart_worker, name="autostart", daemon=True).start()

        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    def get_connection(request: Request) -> Iterator[sqlite3.Connection]:
        connection = connect(request.app.state.settings)
        try:
            yield connection
        finally:
            connection.close()

    def current_session(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> sqlite3.Row:
        token = request.cookies.get(COOKIE_NAME)
        if not token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
        session = get_session(connection, token)
        if not session:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session expired")
        return session

    def require_csrf(
        request: Request,
        session: sqlite3.Row = Depends(current_session),
    ) -> sqlite3.Row:
        provided = request.headers.get("x-csrf-token", "")
        if not provided or provided != session["csrf_token"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid csrf token")
        return session

    def set_session_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            key=COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=settings.secure_cookies,
            max_age=settings.session_ttl_seconds,
            path="/",
        )

    def container_is_protected(container: dict[str, Any]) -> bool:
        labels = container.get("labels") or {}
        return (
            container.get("name", "") in settings.protected_containers
            or labels.get("homelab.protected") == "true"
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/auth/status")
    def auth_status(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, Any]:
        count = user_count(connection)
        payload: dict[str, Any] = {
            "setup_required": count == 0,
            "authenticated": False,
            "read_only": settings.read_only,
            "upgrade_pending": settings.upgrade_pending,
        }
        token = request.cookies.get(COOKIE_NAME)
        if token:
            session = get_session(connection, token)
            if session:
                payload.update(
                    {
                        "authenticated": True,
                        "username": session["username"],
                        "csrf_token": session["csrf_token"],
                    }
                )
        return payload

    @app.post("/api/auth/setup")
    def setup(
        payload: SetupRequest,
        request: Request,
        response: Response,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, Any]:
        if user_count(connection) > 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="already initialized")
        if not verify_setup_token(settings, payload.token):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid setup token")
        try:
            user_id = create_user(connection, payload.username, payload.password)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        token, csrf = create_session(
            connection,
            settings,
            user_id,
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        log_event(connection, "user_created", f"admin user {payload.username!r} created")
        set_session_cookie(response, token)
        return {"authenticated": True, "username": payload.username, "csrf_token": csrf}

    @app.post("/api/auth/login")
    def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, Any]:
        limiter: LoginRateLimiter = request.app.state.rate_limiter
        key = client_ip(request)
        if not limiter.allowed(key):
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="too many attempts")
        user = find_user(connection, payload.username)
        if not user or not verify_password(payload.password, user["password_hash"]):
            limiter.record_failure(key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
        limiter.reset(key)
        token, csrf = create_session(
            connection,
            settings,
            int(user["id"]),
            ip=key,
            user_agent=request.headers.get("user-agent"),
        )
        set_session_cookie(response, token)
        log_event(connection, "login", f"user {payload.username!r} logged in", level="info")
        return {"authenticated": True, "username": user["username"], "csrf_token": csrf}

    @app.post("/api/auth/logout")
    def logout(
        request: Request,
        response: Response,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> dict[str, bool]:
        token = request.cookies.get(COOKIE_NAME)
        if token:
            delete_session(connection, token)
        response.delete_cookie(COOKIE_NAME, path="/")
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(session: sqlite3.Row = Depends(current_session)) -> dict[str, Any]:
        return {
            "username": session["username"],
            "csrf_token": session["csrf_token"],
            "read_only": settings.read_only,
        }

    @app.get("/api/apps")
    def apps(
        request: Request,
        q: str = "",
        category: str = "",
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        catalog = request.app.state.catalog
        selected = search_apps(catalog, query=q, category=category)
        return {
            "apps": [public_app(app, settings, connection) for app in selected],
            "total": len(selected),
            "read_only": settings.read_only,
            "allow_install": settings.allow_install,
            "upgrade_pending": settings.upgrade_pending,
        }

    @app.get("/api/apps/{app_id}")
    def app_detail(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        catalog = request.app.state.catalog
        app = next((item for item in catalog if item["id"] == app_id), None)
        if not app:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="app not found")
        return public_app(app, settings, connection)

    @app.get("/api/containers")
    async def containers(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        try:
            data = await request.app.state.docker.containers()
        except DockerUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Docker unavailable: {exc}",
            ) from exc
        imported = {
            row["id"]: row["imported_at"]
            for row in connection.execute("SELECT id, imported_at FROM imported_containers")
        }
        for container in data:
            container["imported"] = container["id"] in imported
            container["imported_at"] = imported.get(container["id"])
            container["protected"] = container_is_protected(container)
            container["managed_app"] = (container.get("labels") or {}).get("homelab.app-id")
        return {
            "containers": data,
            "read_only": settings.read_only,
            "allow_actions": settings.allow_container_actions,
            "protected": list(settings.protected_containers),
        }

    @app.post("/api/containers/{container_id}/{action}")
    async def container_action(
        container_id: str,
        action: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        session: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        if not settings.allow_container_actions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "container control is disabled "
                    "(set CONTROL_PLANE_ALLOW_CONTAINER_ACTIONS=true)"
                ),
            )
        if action not in {"start", "stop", "restart"}:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown action")
        try:
            data = await request.app.state.docker.containers()
        except DockerUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Docker unavailable: {exc}",
            ) from exc
        container = next(
            (
                item
                for item in data
                if item["id"] == container_id or item["name"] == container_id
            ),
            None,
        )
        if not container:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="container not found")
        if container_is_protected(container):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"container {container['name']} is protected",
            )
        try:
            await request.app.state.docker.container_action(container["name"], action)
        except DockerUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Docker unavailable: {exc}",
            ) from exc
        log_event(
            connection,
            f"container_{action}",
            f"{session['username']} {action} {container['name']}",
            meta={"container": container["name"], "action": action},
        )
        return {"ok": True, "action": action, "container": container["name"]}

    @app.post("/api/containers/{container_id}/import")
    async def import_container(
        container_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        try:
            data = await request.app.state.docker.containers()
        except DockerUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Docker unavailable: {exc}",
            ) from exc
        container = next(
            (item for item in data if item["id"] == container_id or item["name"] == container_id),
            None,
        )
        if not container:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="container not found")
        connection.execute(
            "INSERT INTO imported_containers (id, name, image, project, service, imported_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, image=excluded.image, "
            "project=excluded.project, service=excluded.service, imported_at=excluded.imported_at",
            (
                container["id"],
                container["name"],
                container["image"],
                container["project"],
                container["service"],
                utc_now(),
            ),
        )
        connection.commit()
        log_event(connection, "container_imported", f"imported {container['name']}", level="info")
        return {"ok": True, "container": container}

    @app.delete("/api/containers/{container_id}/import")
    def remove_imported_container(
        container_id: str,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        connection.execute("DELETE FROM imported_containers WHERE id = ?", (container_id,))
        connection.commit()
        return {"ok": True}

    @app.get("/api/containers/{container_id}/logs")
    async def container_logs(
        container_id: str,
        request: Request,
        tail: int = 200,
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        try:
            logs = await request.app.state.docker.logs(container_id, tail)
        except DockerUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Docker unavailable: {exc}",
            ) from exc
        return {"logs": logs, "tail": max(10, min(tail, 1000))}

    @app.get("/api/containers/{container_id}/logs/stream")
    async def stream_container_logs(
        container_id: str,
        request: Request,
        _: sqlite3.Row = Depends(current_session),
    ) -> StreamingResponse:
        async def generator() -> AsyncIterator[str]:
            previous = ""
            while not await request.is_disconnected():
                try:
                    text = await request.app.state.docker.logs(container_id, 200)
                except DockerUnavailable as exc:
                    yield f"data: {json.dumps({'error': str(exc)})}\n\n"
                    break
                if text != previous:
                    yield f"data: {json.dumps({'logs': text}, ensure_ascii=False)}\n\n"
                    previous = text
                await asyncio.sleep(2)

        return StreamingResponse(
            generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/events")
    def events(
        limit: int = 100,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        limit = max(1, min(limit, 500))
        rows = connection.execute(
            "SELECT id, created_at, app_id, level, action, message, meta_json "
            "FROM events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"events": [dict(row) for row in rows]}

    @app.get("/api/settings")
    def read_settings(_: sqlite3.Row = Depends(current_session)) -> dict[str, Any]:
        return {
            "read_only": settings.read_only,
            "allow_install": settings.allow_install,
            "ram_mb": settings.ram_mb,
            "reserve_mb": settings.reserve_mb,
            "app_budget_mb": settings.ram_mb - settings.reserve_mb,
            "upgrade_pending": settings.upgrade_pending,
            "session_ttl_seconds": settings.session_ttl_seconds,
        }

    @app.get("/api/storage")
    def storage(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(current_session),
    ) -> dict[str, Any]:
        return request.app.state.manager.usage(connection)

    @app.post("/api/apps/{app_id}/cleanup")
    def cleanup_app(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        try:
            return request.app.state.manager.cleanup(connection, app_id)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @app.post("/api/apps/{app_id}/remove")
    def remove_app(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        app = next((item for item in request.app.state.catalog if item["id"] == app_id), None)
        if not app:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="app not found")
        try:
            result = request.app.state.manager.remove(connection, app_id)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"ok": True, "app": public_app(app, settings, connection), **result}

    @app.post("/api/apps/{app_id}/install")
    def install_app(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        app = next((item for item in request.app.state.catalog if item["id"] == app_id), None)
        if not app:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="app not found")
        try:
            request.app.state.manager.install(connection, app)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"ok": True, "app": public_app(app, settings, connection)}

    @app.post("/api/apps/{app_id}/update/check")
    def check_app_update(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        app = next((item for item in request.app.state.catalog if item["id"] == app_id), None)
        if not app:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="app not found")
        try:
            result = request.app.state.manager.check_update(app)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        log_event(connection, "update_check", f"checked {app_id}", app_id=app_id, meta=result)
        return result

    @app.post("/api/apps/{app_id}/update/apply")
    def apply_app_update(
        app_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        app = next((item for item in request.app.state.catalog if item["id"] == app_id), None)
        if not app:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="app not found")
        row = connection.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
        if not row or not row["installed"]:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="app is not installed")
        try:
            result = request.app.state.manager.apply_update(connection, app)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return result

    @app.post("/api/apps/{app_id}/{action}")
    def control_app(
        app_id: str,
        action: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        if action not in {"start", "stop", "restart"}:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown action")
        try:
            request.app.state.manager.control(connection, app_id, action)
        except InstallError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return {"ok": True, "action": action}

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app


app = create_app()
