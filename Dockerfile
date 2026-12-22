# syntax=docker/dockerfile:1.7
# ---- web build ----
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

# ---- agent builds, for every platform ----
FROM golang:1.24-alpine AS agent
WORKDIR /agent
COPY agent/ ./
RUN OUT=/agent-dist sh ./build.sh

# ---- app ----
FROM python:3.13-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BACKROOM_STATIC_DIR=/app/web \
    BACKROOM_AGENT_DIR=/app/agent
RUN useradd --create-home --uid 10001 backroom
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/backroom ./backroom
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./
COPY LICENSE ./
RUN pip install . && pip install "sentry-sdk>=2"
COPY --from=web /web/dist /app/web
COPY --from=agent /agent-dist /app/agent
COPY deploy/entrypoint.sh /usr/local/bin/backroom-entrypoint
RUN chmod +x /usr/local/bin/backroom-entrypoint
USER backroom
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=4).status==200 else 1)"
ENTRYPOINT ["backroom-entrypoint"]
CMD ["web"]
