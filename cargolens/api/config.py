"""Runtime settings, read from environment variables (12-factor style, so the same code runs locally and on AWS).

    CARGOLENS_DATABASE_URL   default sqlite:///data/app/cargolens.db  (PostgreSQL on AWS)
    CARGOLENS_SECRET         JWT signing key; if unset locally, a random key is created in data/app/.secret
    CARGOLENS_APP_DIR        where rendered scan layers live (default data/app)
    CARGOLENS_COOKIE_SECURE  "1" in production (HTTPS only cookies)
    CARGOLENS_SIMULATION     "1" enables simulated inspection outcomes from synthetic ground truth
"""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path


class Settings:
    def __init__(self) -> None:
        self.app_dir = Path(os.environ.get("CARGOLENS_APP_DIR", "data/app"))
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.database_url = os.environ.get("CARGOLENS_DATABASE_URL", f"sqlite:///{(self.app_dir / 'cargolens.db').as_posix()}")
        self.secret = os.environ.get("CARGOLENS_SECRET") or self._local_secret()
        self.cookie_secure = os.environ.get("CARGOLENS_COOKIE_SECURE", "0") == "1"
        self.simulation = os.environ.get("CARGOLENS_SIMULATION", "1") == "1"
        self.token_minutes = int(os.environ.get("CARGOLENS_TOKEN_MINUTES", "480"))   # one shift

    def _local_secret(self) -> str:
        path = self.app_dir / ".secret"
        if not path.exists():
            path.write_text(secrets.token_urlsafe(48))
        return path.read_text().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
