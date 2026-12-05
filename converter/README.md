# HomeLab Converter — MVP

Локальный конвертер документов и изображений. Первый этап: **без видео**.

## Что поддерживается

| Источник | Целевые форматы |
|---|---|
| JPG/PNG/WebP/TIFF/BMP/GIF/HEIC | JPG, PNG, WebP, TIFF, PDF |
| DOCX/DOC/ODT/RTF/TXT/XLSX/XLS/ODS/PPTX/PPT/ODP | PDF |
| Markdown/HTML | DOCX |
| PDF | PNG (ZIP, до 20 страниц) |

Движки:

- ImageMagick — изображения;
- img2pdf — изображения → PDF;
- LibreOffice headless — документы → PDF;
- Pandoc — Markdown/HTML → DOCX;
- Poppler — PDF → PNG;
- Ghostscript/qpdf — запасные PDF-инструменты.

## Быстрый старт

```bash
cd converter
cp .env.example .env
nano .env

# задайте длинный пароль
docker compose up -d --build
```

Открыть:

```text
http://IP:8096/
```

После подключения к nginx:

```text
http://IP:24/convert/
```

## Пароль

`CONVERTER_PASSWORD` — отдельный пароль конвертера, не пароль Control Plane.

Почему отдельный:

- конвертер может работать независимо от панели;
- UI не даёт доступ к Docker;
- проще ограничить и обновлять отдельно.

В будущем можно сделать единый вход через Control Plane.

## Ограничения

- один worker: одновременно одна конвертация;
- максимум 200 МБ на файл;
- результаты удаляются через 24 часа;
- PDF → PNG только первые 20 страниц;
- нет видео, аудио и OCR (следующие этапы);
- сложная вёрстка Office может отличаться;
- DRM и защищённые PDF не поддерживаются.

## Безопасность

- контейнер работает не от root (UID 1000);
- `no-new-privileges`;
- лимиты RAM/CPU;
- фиксированные команды без shell;
- файлы сохраняются в уникальные UUID-каталоги;
- имена файлов не используются в путях;
- TTL-очистка;
- нет доступа к Docker socket;
- для самой конвертации внешняя сеть не используется; входящий HTTP — только через nginx.

## nginx

Скопировать `nginx/convert.conf` в `nginx/conf.d/convert.conf` на сервере:

```nginx
location /convert/ {
    proxy_pass http://host.docker.internal:8096/;
    client_max_body_size 210m;
    proxy_request_buffering off;
    proxy_read_timeout 300s;
}
```

Затем:

```bash
docker compose exec nginx nginx -t
docker compose restart nginx
```

## Интеграция с Control Plane

Позже можно:

- добавить Converter в каталог как managed app;
- добавить карточку на главный дашборд;
- сделать общий вход через сессию панели;
- добавить видео/аудио/OCR;
- вынести очередь в Redis, если появится несколько worker'ов.

## Разработка

Backend: FastAPI + SQLite + один фоновый worker.

```bash
cd converter/backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

export CONVERTER_PASSWORD=dev-password
export CONVERTER_DATA_DIR=/tmp/converter-data
uvicorn app:app --host 127.0.0.1 --port 8096 --reload
```

Тесты:

```bash
pytest tests -q
```

## Следующий этап

1. Проверить image/doc конвертации на сервере.
2. Добавить видео/аудио через FFmpeg.
3. Добавить OCR Tesseract.
4. Добавить SSE-прогресс.
5. Интегрировать в Control Plane и дашборд.
