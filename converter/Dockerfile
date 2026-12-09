FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    CONVERTER_DATA_DIR=/data

RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    libreoffice-calc \
    libreoffice-impress \
    imagemagick \
    ghostscript \
    poppler-utils \
    pandoc \
    qpdf \
    libheif-examples \
    fonts-dejavu-core \
    fonts-liberation \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Offline-friendly trusted packages from Debian (PyPI is not always reachable).
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-fastapi \
    python3-uvicorn \
    python3-python-multipart \
    && rm -rf /var/lib/apt/lists/*

# ImageMagick blocks PDF by default; allow PDF write for image -> PDF.
RUN sed -i 's/rights="none" pattern="PDF"/rights="read|write" pattern="PDF"/' \
    /etc/ImageMagick-7/policy.xml 2>/dev/null || true

WORKDIR /app
COPY backend/app.py /app/app.py
COPY static /app/static

RUN useradd --create-home --uid 1000 converter \
    && mkdir -p /data \
    && chown -R converter:converter /data

USER converter
EXPOSE 8096

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8096/api/health || exit 1

CMD ["/usr/bin/python3", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8096"]
