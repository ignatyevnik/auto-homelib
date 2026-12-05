from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import img2pdf
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

COOKIE = 'converter_session'
DATA_DIR = Path(os.environ.get('CONVERTER_DATA_DIR', '/data'))
DB_PATH = Path(os.environ.get('CONVERTER_DB', str(DATA_DIR / 'converter.db')))
_CANDIDATE_STATIC = Path(__file__).resolve().parent / 'static'
if not _CANDIDATE_STATIC.is_dir():
    _CANDIDATE_STATIC = Path(__file__).resolve().parent.parent / 'static'
STATIC_DIR = _CANDIDATE_STATIC
MAX_UPLOAD = int(os.environ.get('CONVERTER_MAX_UPLOAD_MB', '200')) * 1024 * 1024
TTL_HOURS = int(os.environ.get('CONVERTER_TTL_HOURS', '24'))
PASSWORD = os.environ.get('CONVERTER_PASSWORD', '')

IMAGE_EXTS = {'jpg', 'jpeg', 'png', 'webp', 'tif', 'tiff', 'bmp', 'gif', 'heic'}
DOC_EXTS = {'docx', 'doc', 'odt', 'rtf', 'txt', 'xlsx', 'xls', 'ods', 'pptx', 'ppt', 'odp'}
MD_EXTS = {'md', 'markdown', 'html', 'htm'}
PDF_EXTS = {'pdf'}
IMAGE_TARGETS = {'jpg', 'png', 'webp', 'tiff', 'pdf'}
DOC_TARGETS = {'pdf'}
PDF_TARGETS = {'png'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    csrf TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    source_ext TEXT NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    job_dir TEXT NOT NULL,
    output_name TEXT
);
'''

WORKER_STOP = threading.Event()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    connection = connect()
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


def source_kind(extension: str) -> str | None:
    if extension in IMAGE_EXTS:
        return 'image'
    if extension in DOC_EXTS:
        return 'document'
    if extension in MD_EXTS:
        return 'markdown'
    if extension in PDF_EXTS:
        return 'pdf'
    return None


def targets_for(extension: str) -> list[str]:
    kind = source_kind(extension)
    if kind == 'image':
        return sorted(IMAGE_TARGETS)
    if kind == 'document':
        return sorted(DOC_TARGETS)
    if kind == 'markdown':
        return ['docx']
    if kind == 'pdf':
        return sorted(PDF_TARGETS)
    return []


def format_matrix() -> dict[str, Any]:
    return {
        'image': {'sources': sorted(IMAGE_EXTS), 'targets': sorted(IMAGE_TARGETS)},
        'document': {'sources': sorted(DOC_EXTS), 'targets': sorted(DOC_TARGETS)},
        'markdown': {'sources': sorted(MD_EXTS), 'targets': ['docx']},
        'pdf': {'sources': sorted(PDF_EXTS), 'targets': sorted(PDF_TARGETS)},
    }


def run(command: list[str], timeout: int = 180) -> None:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or 'command failed').strip()[-1200:]
        raise RuntimeError(detail)


def convert(job: sqlite3.Row) -> tuple[str, str]:
    job_dir = Path(job['job_dir'])
    source = job_dir / f"input.{job['source_ext']}"
    target = job['target']
    extension = job['source_ext']
    kind = source_kind(extension)

    if kind == 'image' and target == 'pdf':
        output = job_dir / 'converted.pdf'
        with output.open('wb') as handle:
            handle.write(img2pdf.convert(str(source)))
        return output.name, 'application/pdf'

    if kind == 'image':
        output = job_dir / f'converted.{target}'
        run(['convert', str(source), '-auto-orient', '-strip', str(output)])
        return output.name, f'image/{target if target != "tiff" else "tiff"}'

    if kind == 'document' and target == 'pdf':
        run([
            'libreoffice', '--headless', '--norestore', '--nologo',
            '--convert-to', 'pdf', '--outdir', str(job_dir), str(source),
        ])
        result = job_dir / f'input.pdf'
        if not result.exists():
            matches = list(job_dir.glob('*.pdf'))
            if not matches:
                raise RuntimeError('LibreOffice did not create a PDF')
            result = matches[0]
        result.replace(job_dir / 'converted.pdf')
        return 'converted.pdf', 'application/pdf'

    if kind == 'markdown' and target == 'docx':
        output = job_dir / 'converted.docx'
        run(['pandoc', str(source), '-o', str(output)])
        return output.name, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

    if kind == 'pdf' and target == 'png':
        prefix = job_dir / 'page'
        run(['pdftoppm', '-png', '-r', '150', '-f', '1', '-l', '20', str(source), str(prefix)])
        pages = sorted(job_dir.glob('page-*.png'))
        if not pages:
            raise RuntimeError('no PDF pages extracted')
        archive = job_dir / 'converted.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
            for page in pages:
                bundle.write(page, page.name)
                page.unlink()
        return archive.name, 'application/zip'

    raise RuntimeError(f'unsupported conversion: {extension} -> {target}')


def worker_loop() -> None:
    while not WORKER_STOP.is_set():
        connection = connect()
        try:
            row = connection.execute(
                "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at LIMIT 1"
            ).fetchone()
            if not row:
                time.sleep(1)
                continue
            connection.execute(
                "UPDATE jobs SET status='processing', updated_at=? WHERE id=?",
                (now(), row['id']),
            )
            connection.commit()
            try:
                output_name, _ = convert(row)
                connection.execute(
                    "UPDATE jobs SET status='done', output_name=?, updated_at=? WHERE id=?",
                    (output_name, now(), row['id']),
                )
            except Exception as exc:  # noqa: BLE001 - job failure must be stored
                connection.execute(
                    "UPDATE jobs SET status='error', error=?, updated_at=? WHERE id=?",
                    (str(exc)[-2000:], now(), row['id']),
                )
            connection.commit()
        except Exception:
            time.sleep(2)
        finally:
            connection.close()


def cleanup_loop() -> None:
    while not WORKER_STOP.is_set():
        time.sleep(3600)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=TTL_HOURS)).isoformat(timespec='seconds')
        connection = connect()
        try:
            rows = connection.execute(
                "SELECT id, job_dir FROM jobs WHERE status IN ('done','error') AND updated_at < ?",
                (cutoff,),
            ).fetchall()
            for row in rows:
                shutil.rmtree(row['job_dir'], ignore_errors=True)
                connection.execute('DELETE FROM jobs WHERE id=?', (row['id'],))
            connection.commit()
        finally:
            connection.close()


class LoginBody(BaseModel):
    password: str = Field(min_length=1, max_length=512)


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not PASSWORD:
            raise RuntimeError('CONVERTER_PASSWORD is not set')
        init_db()
        WORKER_STOP.clear()
        threading.Thread(target=worker_loop, name='converter-worker', daemon=True).start()
        threading.Thread(target=cleanup_loop, name='converter-cleanup', daemon=True).start()
        yield
        WORKER_STOP.set()

    app = FastAPI(title='HomeLab Converter', version='0.1.0', lifespan=lifespan)

    def get_connection() -> AsyncIterator[sqlite3.Connection]:
        connection = connect()
        try:
            yield connection
        finally:
            connection.close()

    def current_session(
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ) -> sqlite3.Row:
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='not authenticated')
        row = connection.execute(
            'SELECT * FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),)
        ).fetchone()
        if not row or datetime.fromisoformat(row['expires_at']) <= datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='session expired')
        return row

    def require_csrf(
        request: Request,
        session: sqlite3.Row = Depends(current_session),
    ) -> sqlite3.Row:
        provided = request.headers.get('x-csrf-token', '')
        if not hmac.compare_digest(provided, session['csrf']):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='invalid csrf token')
        return session

    @app.get('/api/health')
    def health() -> dict[str, str]:
        return {'status': 'ok'}

    @app.get('/api/me')
    def me(session: sqlite3.Row = Depends(current_session)) -> dict[str, str]:
        return {'authenticated': 'true', 'csrf': session['csrf']}

    @app.post('/api/login')
    def login(payload: LoginBody, response: Response, connection: sqlite3.Connection = Depends(get_connection)) -> dict[str, str]:
        if not hmac.compare_digest(payload.password.encode(), PASSWORD.encode()):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='invalid password')
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(timespec='seconds')
        connection.execute(
            'INSERT INTO sessions (token_hash, csrf, expires_at) VALUES (?, ?, ?)',
            (hashlib.sha256(token.encode()).hexdigest(), csrf, expires),
        )
        connection.commit()
        response.set_cookie(COOKIE, token, httponly=True, samesite='lax', max_age=43200)
        return {'authenticated': 'true', 'csrf': csrf}

    @app.post('/api/logout')
    def logout(request: Request, response: Response, connection: sqlite3.Connection = Depends(get_connection)) -> dict[str, bool]:
        token = request.cookies.get(COOKIE)
        if token:
            connection.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))
            connection.commit()
        response.delete_cookie(COOKIE)
        return {'ok': True}

    @app.get('/api/formats')
    def formats(_: sqlite3.Row = Depends(current_session)) -> dict[str, Any]:
        return format_matrix()

    @app.get('/api/jobs')
    def jobs(connection: sqlite3.Connection = Depends(get_connection), _: sqlite3.Row = Depends(current_session)) -> dict[str, Any]:
        rows = connection.execute(
            'SELECT id, created_at, filename, source_ext, target, status, error FROM jobs ORDER BY created_at DESC LIMIT 30'
        ).fetchall()
        return {'jobs': [dict(row) for row in rows], 'ttl_hours': TTL_HOURS}

    @app.post('/api/jobs')
    async def create_job(
        file: UploadFile = File(...),
        target: str = Form(...),
        connection: sqlite3.Connection = Depends(get_connection),
        _: sqlite3.Row = Depends(require_csrf),
    ) -> dict[str, Any]:
        extension = Path(file.filename or '').suffix.lower().lstrip('.')
        target = target.lower().strip()
        if not extension or not source_kind(extension):
            raise HTTPException(status_code=400, detail='unsupported source format')
        if target not in targets_for(extension):
            raise HTTPException(status_code=400, detail=f'unsupported target for {extension}')
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail='file is too large')
        job_id = uuid.uuid4().hex
        job_dir = DATA_DIR / 'jobs' / job_id
        job_dir.mkdir(parents=True, exist_ok=False)
        (job_dir / f'input.{extension}').write_bytes(data)
        connection.execute(
            'INSERT INTO jobs (id, created_at, updated_at, filename, source_ext, target, status, job_dir) '
            "VALUES (?, ?, ?, ?, ?, ?, 'queued', ?)",
            (job_id, now(), now(), (file.filename or 'upload')[:240], extension, target, str(job_dir)),
        )
        connection.commit()
        return {'id': job_id, 'status': 'queued', 'target': target}

    @app.get('/api/jobs/{job_id}')
    def job_status(job_id: str, connection: sqlite3.Connection = Depends(get_connection), _: sqlite3.Row = Depends(current_session)) -> dict[str, Any]:
        row = connection.execute(
            'SELECT id, created_at, updated_at, filename, source_ext, target, status, error, output_name FROM jobs WHERE id=?',
            (job_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail='job not found')
        return dict(row)

    @app.get('/api/jobs/{job_id}/download')
    def download(job_id: str, connection: sqlite3.Connection = Depends(get_connection), _: sqlite3.Row = Depends(current_session)) -> FileResponse:
        row = connection.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        if not row or row['status'] != 'done' or not row['output_name']:
            raise HTTPException(status_code=404, detail='result not ready')
        path = Path(row['job_dir']) / row['output_name']
        if not path.exists():
            raise HTTPException(status_code=404, detail='result missing')
        media = 'application/pdf' if path.suffix == '.pdf' else 'application/octet-stream'
        return FileResponse(path, filename=path.name, media_type=media)

    static_dir = STATIC_DIR
    if static_dir.is_dir():
        app.mount('/', StaticFiles(directory=str(static_dir), html=True), name='static')
    return app


app = create_app()
