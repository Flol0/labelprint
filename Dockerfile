# syntax=docker/dockerfile:1
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data UPLOAD_DIR=/tmp/labelprint-uploads

# tesseract is only needed to recognise shops in photos/screenshots (PDFs carry their own text)
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY labelprint labelprint

# Tests: docker build --target test .
FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY tests tests
COPY pyproject.toml .
RUN python -m pyflakes labelprint tests && python -m pytest -q -p no:cacheprovider tests

FROM base AS runtime
ARG VERSION=dev
LABEL org.opencontainers.image.title="labelprint" \
      org.opencontainers.image.description="Web UI and REST API for Zebra (ZPL) network label printers: shipping labels from PDF/images, text labels, shop profiles" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://github.com/Flol0/labelprint" \
      org.opencontainers.image.licenses="MIT"
RUN useradd --system --uid 10001 --home-dir /data labelprint \
 && mkdir -p /data && chown labelprint /data
USER labelprint
VOLUME /data
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8090/healthz', timeout=3).status != 200)"
CMD ["python", "-m", "labelprint"]
