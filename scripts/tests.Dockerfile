# Image of scripts/tests.sh for the backend: Python 3.13 and the uv version pinned by backend/pyproject.toml.
FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.13-slim-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
# what the CI runner (ubuntu-latest) provides and the backend tests use
RUN apt-get update && apt-get install -y --no-install-recommends libmagic1 git && rm -rf /var/lib/apt/lists/*
ENV UV_LINK_MODE=copy UV_CACHE_DIR=/cache/uv UV_PROJECT_ENVIRONMENT=/cache/venv
