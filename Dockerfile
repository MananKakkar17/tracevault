# One image: the web app is built here and served by the API, so there is one address,
# one service and nothing to proxy. Build from the project root:
#   docker build -t tracevault .

# ---- 1. Build the web app
FROM node:22-slim AS web
WORKDIR /build
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
# The public address goes into the link-preview tags (Render sets it; empty when run locally).
ARG RENDER_EXTERNAL_URL=""
ENV RENDER_EXTERNAL_URL=$RENDER_EXTERNAL_URL
RUN npm run build

# ---- 2. The server
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/apps/api/.venv/bin:$PATH" \
    MODEL_CACHE_DIR=/app/.model_cache \
    WEB_DIR=/app/apps/web/dist \
    LOG_JSON=true
RUN pip install --no-cache-dir uv

WORKDIR /app
# Dependencies first, so a code change does not download them again.
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/
COPY apps/api/src apps/api/src
RUN cd apps/api && uv sync --frozen --no-dev --no-group ingest

# The checks and the access model read these (paths are relative to the project layout).
COPY data data
COPY evals evals
COPY --from=web /build/dist apps/web/dist

# Download the search model now, so a cold start does not have to.
RUN python -c "from tracevault.indexing.embeddings import LocalEmbedder as E; E(cache_dir='/app/.model_cache').embed_query('warm up')"

# A fixed number lets Kubernetes check that the container does not run as root.
RUN useradd --system --uid 10001 --no-create-home app && chown -R 10001 /app/.model_cache
USER app
EXPOSE 8000
# Render tells the server which port to use through PORT.
CMD ["sh", "-c", "exec uvicorn tracevault.api.main:create --factory --host 0.0.0.0 --port ${PORT:-8000}"]
