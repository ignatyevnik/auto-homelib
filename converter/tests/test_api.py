from __future__ import annotations

import io
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest
from PIL import Image

DATA_DIR = tempfile.mkdtemp(prefix='converter-test-')
os.environ['CONVERTER_PASSWORD'] = 'test-password'
os.environ['CONVERTER_DATA_DIR'] = DATA_DIR
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402


def test_health() -> None:
    with TestClient(app) as client:
        assert client.get('/api/health').status_code == 200


def test_auth_and_formats() -> None:
    with TestClient(app) as client:
        assert client.get('/api/me').status_code == 401
        assert client.post('/api/login', json={'password': 'wrong'}).status_code == 401
        response = client.post('/api/login', json={'password': 'test-password'})
        assert response.status_code == 200
        csrf = response.json()['csrf']
        formats = client.get('/api/formats')
        assert formats.status_code == 200
        assert 'image' in formats.json()
        assert client.post('/api/logout').status_code == 200

        response = client.post(
            '/api/jobs',
            files={'file': ('photo.png', b'not-a-real-png', 'image/png')},
            data={'target': 'jpg'},
        )
        assert response.status_code in {401, 403}


@pytest.mark.skipif(os.name == 'nt', reason='ImageMagick is not installed locally on Windows')
def test_image_to_pdf_job() -> None:
    image = Image.new('RGB', (32, 32), 'white')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    data = buffer.getvalue()

    with TestClient(app) as client:
        response = client.post('/api/login', json={'password': 'test-password'})
        csrf = response.json()['csrf']
        response = client.post(
            '/api/jobs',
            headers={'X-CSRF-Token': csrf},
            files={'file': ('image.png', data, 'image/png')},
            data={'target': 'pdf'},
        )
        assert response.status_code == 200, response.text
        job_id = response.json()['id']
        result = None
        for _ in range(30):
            result = client.get(f'/api/jobs/{job_id}').json()
            if result['status'] in {'done', 'error'}:
                break
            time.sleep(0.2)
        assert result['status'] == 'done', result
        download = client.get(f'/api/jobs/{job_id}/download')
        assert download.status_code == 200
        assert download.content.startswith(b'%PDF')
