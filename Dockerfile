# syntax=docker/dockerfile:1
#
# PokerLab in one image: the API and the built frontend, served from one origin by a
# single server process. See docs/deployment.md.
#
#   docker build -t pokerlab .
#   docker run --rm -p 127.0.0.1:8000:8000 -v pokerlab-data:/data pokerlab
#
# Three stages: build the frontend (Node), install the backend into a virtualenv
# (Python), then copy only those results into a slim runtime image. No compilers, Node,
# npm, pip caches, tests or sources other than the installed package end up in it.

ARG PYTHON_VERSION=3.13
ARG NODE_VERSION=24

# ---------------------------------------------------------------- frontend build
FROM node:${NODE_VERSION}-trixie-slim AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Typecheck and build (dist/). VITE_API_BASE_URL stays empty: the API is the same origin.
RUN npm run build

# ---------------------------------------------------------------- backend install
FROM python:${PYTHON_VERSION}-slim-trixie AS backend
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
# Exact versions the test suite ran with; the package itself adds no others.
COPY backend/requirements.lock /tmp/requirements.lock
RUN /venv/bin/pip install -r /tmp/requirements.lock
COPY backend/pyproject.toml /src/pyproject.toml
COPY backend/pokerlab /src/pokerlab
RUN /venv/bin/pip install --no-deps /src \
 && /venv/bin/python -c "import pokerlab.api.app" \
 && /venv/bin/pip uninstall -y pip setuptools >/dev/null 2>&1 || true

# ---------------------------------------------------------------- runtime
FROM python:${PYTHON_VERSION}-slim-trixie
# Nothing here installs packages, so pip (and the libraries it bundles) goes.
RUN python -m pip uninstall -y pip >/dev/null 2>&1 && ! python -m pip --version 2>/dev/null
# An unprivileged user owns only the data and backup directories; the code is read-only.
RUN groupadd --system --gid 10001 pokerlab \
 && useradd --system --uid 10001 --gid pokerlab --home-dir /nonexistent --no-create-home \
      --shell /usr/sbin/nologin pokerlab \
 && mkdir -p /data /backups \
 && chown pokerlab:pokerlab /data /backups
COPY --from=backend /venv /venv
COPY --from=frontend /src/dist /app/static

# Settings for a public server; override any of them at run time (docker run -e, or the
# Compose env file). Exactly one server process: games and experiments live in memory.
ENV PATH=/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    POKERLAB_HOST=0.0.0.0 \
    POKERLAB_PORT=8000 \
    POKERLAB_STATIC_DIR=/app/static \
    POKERLAB_DATA_DIR=/data \
    POKERLAB_BACKUP_DIR=/backups \
    POKERLAB_CORS_ORIGINS= \
    POKERLAB_ALLOW_SEED= \
    POKERLAB_RATE_LIMIT=1 \
    POKERLAB_LAB_ENABLED=1 \
    POKERLAB_LAB_WORKERS=1 \
    POKERLAB_LAB_NICE=10 \
    POKERLAB_LAB_MAX_SECONDS=600 \
    POKERLAB_LAB_MAX_RUNTIME=1200 \
    FORWARDED_ALLOW_IPS=127.0.0.1

USER pokerlab
WORKDIR /app
EXPOSE 8000
VOLUME ["/data", "/backups"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
CMD ["python", "-m", "pokerlab"]
