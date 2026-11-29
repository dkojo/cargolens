"""Runtime settings, read from environment variables (12-factor style, so the same code runs locally and on AWS).

    CARGOLENS_ENV            development (default) | production
    CARGOLENS_DATABASE_URL   default sqlite:///data/app/cargolens.db ; production: postgresql+psycopg://...
    CARGOLENS_SECRET         JWT signing key (required in production; locally a random key in data/app/.secret)
    CARGOLENS_APP_DIR        where rendered scan layers live (default data/app)
    CARGOLENS_SIMULATION     "1" enables simulated inspection outcomes from synthetic ground truth
    CARGOLENS_TRUST_PROXY    "1" when behind the Caddy reverse proxy (use X-Forwarded-For for client IPs)
    CARGOLENS_RISK_MODEL     risk release to serve (risk_release.py); empty = the baseline scores in the bundle
    CARGOLENS_METRICS_PORT   serve Prometheus metrics on this port (Kubernetes only; never published)
    CARGOLENS_TOKEN_MINUTES  session length (default 480 = one shift)

Production mode turns on HTTPS-only cookies and HSTS, and hides the interactive API docs.
"""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path


class Settings:
    def __init__(self) -> None:
        self.env = os.environ.get("CARGOLENS_ENV", "development")
        self.production = self.env == "production"
        self.app_dir = Path(os.environ.get("CARGOLENS_APP_DIR", "data/app"))
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.database_url = os.environ.get("CARGOLENS_DATABASE_URL", f"sqlite:///{(self.app_dir / 'cargolens.db').as_posix()}")
        secret = os.environ.get("CARGOLENS_SECRET")
        if self.production and (not secret or len(secret) < 32):
            raise RuntimeError("CARGOLENS_SECRET (>= 32 chars) is required in production")
        self.secret = secret or self._local_secret()
        self.cookie_secure = self.production or os.environ.get("CARGOLENS_COOKIE_SECURE", "0") == "1"
        self.simulation = os.environ.get("CARGOLENS_SIMULATION", "1") == "1"
        self.trust_proxy = os.environ.get("CARGOLENS_TRUST_PROXY", "0") == "1"
        self.risk_model = os.environ.get("CARGOLENS_RISK_MODEL", "").strip()
        self.metrics_port = int(os.environ.get("CARGOLENS_METRICS_PORT") or "0")
        self.token_minutes = int(os.environ.get("CARGOLENS_TOKEN_MINUTES", "480"))

    def _local_secret(self) -> str:
        path = self.app_dir / ".secret"
        if not path.exists():
            path.write_text(secrets.token_urlsafe(48))
        return path.read_text().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
