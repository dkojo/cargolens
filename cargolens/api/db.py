"""Database schema.

Ground truth lives in its OWN table and is read only by the simulated-inspection endpoint, so
no screen, ranking or explanation can accidentally use it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))            # officer | supervisor | auditor
    password_hash: Mapped[str] = mapped_column(String(128))


class Shipment(Base):
    __tablename__ = "shipments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    arrival_date: Mapped[str] = mapped_column(String(10), index=True)
    container_id: Mapped[str] = mapped_column(String(16))
    origin: Mapped[str] = mapped_column(String(64))
    regime: Mapped[str] = mapped_column(String(32))
    declared_summary: Mapped[str] = mapped_column(Text)
    risk_score: Mapped[int] = mapped_column(Integer, index=True)
    risk_probability: Mapped[float] = mapped_column(Float)
    band: Mapped[str] = mapped_column(String(8), index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    top_flags: Mapped[list] = mapped_column(JSON)
    record: Mapped[dict] = mapped_column(JSON)               # declaration, shipper, consignee (no ground truth)
    analysis: Mapped[dict] = mapped_column(JSON)             # pipeline output
    risk: Mapped[dict] = mapped_column(JSON)                 # score, band, SHAP factors


class GroundTruth(Base):
    __tablename__ = "ground_truth"
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class RiskRelease(Base):
    """A risk model version loaded beside the baseline (risk_release.py). API pods serve it only once approved."""
    __tablename__ = "risk_releases"
    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))          # of the release file the scores came from
    card: Mapped[dict] = mapped_column(JSON, default=dict)   # how it was trained and chosen
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    gate: Mapped[dict] = mapped_column(JSON, default=dict)   # the last gate report (gate.py)


class ModelScore(Base):
    """One shipment's score under one risk release. The baseline's scores stay in the shipments table."""
    __tablename__ = "model_scores"
    version: Mapped[str] = mapped_column(ForeignKey("risk_releases.version"), primary_key=True)
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    risk_score: Mapped[int] = mapped_column(Integer)
    risk_probability: Mapped[float] = mapped_column(Float)
    band: Mapped[str] = mapped_column(String(8))
    risk: Mapped[dict] = mapped_column(JSON)


class RevokedToken(Base):
    """Sessions ended by logout. Checked on every request, so a stolen cookie stops working after logout."""
    __tablename__ = "revoked_tokens"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEntry(Base):
    """Append-only, hash-chained log of every decision (see audit.py)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ts: Mapped[str] = mapped_column(String(32))             # exact ISO timestamp string that is hashed
    username: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    shipment_id: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


_engine = None
_Session = None


def engine():
    global _engine, _Session
    if _engine is None:
        url = get_settings().database_url
        kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
        _engine = create_engine(url, **kwargs)
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def session():
    engine()
    return _Session()


def get_db():
    db = session()
    try:
        yield db
    finally:
        db.close()


def create_all() -> None:
    Base.metadata.create_all(engine())
