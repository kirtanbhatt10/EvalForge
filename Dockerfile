# ---- dashboard build ---------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- runtime -------------------------------------------------------------------
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EVALFORGE_HOME=/data
RUN useradd --create-home --uid 10001 evalforge \
    && mkdir -p /data && chown evalforge:evalforge /data
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# Ship the built dashboard inside the package so the API serves it at "/".
COPY --from=web /web/dist ./src/evalforge/server/static
RUN pip install ".[server,postgres]" && rm -rf /app/src
USER evalforge
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"
# Migrations run automatically at startup (create_app -> Database.upgrade()).
CMD ["uvicorn", "evalforge.server.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
