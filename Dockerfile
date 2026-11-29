# syntax=docker/dockerfile:1
# CargoLens serving tier: FastAPI + built React app. No ML libraries (inference runs offline, see cargolens/api/bundle.py).

# ---- 1. Build the web app ---------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
# Lockfile install with dependency install scripts disabled (none of the packages needs one).
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- 2. Runtime ------------------------------------------------------------------------
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CARGOLENS_APP_DIR=/srv/app
# Apply Debian security updates, then create the unprivileged runtime user.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --create-home --home-dir /home/cargolens cargolens \
 && mkdir -p /srv/app && chown cargolens /srv/app
WORKDIR /app
COPY requirements-api.lock .
# pip is only needed at build time: removing it also removes the copies of urllib3, msgpack and
# setuptools it bundles, which image scanners otherwise report.
# Hash-locked wheels only: every file is verified against requirements-api.lock and no build scripts run.
RUN pip install --require-hashes --only-binary :all: -r requirements-api.lock \
 && pip uninstall -y pip setuptools wheel
# Only the modules the serving tier needs.
COPY cargolens/__init__.py cargolens/catalog.py cargolens/
COPY cargolens/api/__init__.py cargolens/api/main.py cargolens/api/db.py cargolens/api/config.py \
     cargolens/api/security.py cargolens/api/audit.py cargolens/api/ratelimit.py cargolens/api/loader.py \
     cargolens/api/risk_release.py cargolens/api/gate.py cargolens/api/metrics.py cargolens/api/
COPY --from=web /web/dist web/dist
USER cargolens
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
# Only Caddy can reach this port (it is not published), so trusting its forwarded headers is safe.
CMD ["uvicorn", "cargolens.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
