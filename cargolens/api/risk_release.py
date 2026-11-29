"""Risk model releases: versioned scores that sit beside the baseline in the shared database.

The scores come from offline inference (D-021), so a new risk model reaches officers as data, not code. A
release file (risk-<sha256 prefix>.json.gz, exported by cargolens.risk.release) holds one model's score for every
shipment. Loading it only ADDS rows: pods that serve another version are unaffected, and rolling back means
serving the previous version again. Nothing is overwritten, so there is nothing to undo.
"""

from __future__ import annotations

import gzip
import json
import math
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import AuditEntry, ModelScore, RiskRelease, Shipment

BASELINE = "baseline"
VERSION = re.compile(r"[a-z0-9][a-z0-9.-]{0,31}")
BANDS = {"high", "medium", "low"}


class ReleaseError(Exception):
    """The release is malformed, incomplete or conflicts with one already loaded."""


def problems(row: dict) -> str | None:
    """Why this score row must not be shown to an officer, or None if it is sound."""
    p, risk = row.get("risk_probability"), row.get("risk")
    if not isinstance(p, float) or not math.isfinite(p) or not 0 <= p <= 1:
        return "probability is not a number between 0 and 1"
    if row.get("risk_score") != round(p * 100):
        return "score does not match the probability"
    if row.get("band") not in BANDS:
        return "unknown band"
    # An officer must always see why: a score without its factors is not served.
    if not isinstance(risk, dict) or not risk.get("top_factors") or not risk.get("all_factors"):
        return "no explanation"
    return None


def load_release(db: Session, raw: bytes, version: str, sha256: str) -> int:
    """Add a release's scores. Returns how many rows were added (0 if this release is already loaded)."""
    if not VERSION.fullmatch(version) or version == BASELINE:
        raise ReleaseError("not a valid release version")
    existing = db.get(RiskRelease, version)
    if existing:
        if existing.sha256 != sha256:
            raise ReleaseError(f"{version} is already loaded from a different file: use a new version name")
        return 0
    data = json.loads(gzip.decompress(raw))
    if data.get("version") != version:
        raise ReleaseError(f"the file holds {data.get('version')!r}, not {version!r}")
    rows = data["rows"]
    ids, known = [r["id"] for r in rows], set(db.scalars(select(Shipment.id)))
    if len(ids) != len(set(ids)) or set(ids) != known:
        raise ReleaseError("the release must score every loaded shipment exactly once")
    for r in rows:
        why = problems(r)
        if why:
            raise ReleaseError(f"{r['id']}: {why}")
    db.add(RiskRelease(version=version, sha256=sha256, card=data.get("card", {}), approved=False, gate={}))
    db.flush()
    db.add_all(ModelScore(version=version, shipment_id=r["id"], risk_score=r["risk_score"],
                          risk_probability=r["risk_probability"], band=r["band"], risk=r["risk"]) for r in rows)
    db.commit()
    return len(rows)


def not_servable(db: Session, version: str) -> str | None:
    """Why a pod must not serve this version, or None. Fails closed: unapproved or incomplete is never served."""
    if not version:
        return None
    rel = db.get(RiskRelease, version)
    if rel is None:
        return "is not loaded"
    if not rel.approved:
        return "is not approved by the gate"
    scored = db.scalar(select(func.count()).select_from(ModelScore).where(ModelScore.version == version))
    total = db.scalar(select(func.count()).select_from(Shipment))
    return None if scored == total else f"has scores for {scored} of {total} shipments"


def is_unused(db: Session) -> bool:
    """True until someone signs in: a fresh database, where the Rollout has no stable version to compare with."""
    return db.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.action == "login")) == 0
