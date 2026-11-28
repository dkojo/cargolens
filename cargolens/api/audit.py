"""Tamper-evident audit trail.

Each entry stores the SHA-256 of its own content plus the previous entry's hash. Changing,
deleting or reordering any past entry breaks every hash after it, and `verify_chain` reports
exactly where. This is the same idea as a blockchain ledger, without the distributed part. It is
enough to show an auditor that the decision record has not been edited after the fact.
"""

from __future__ import annotations

import hashlib
import json

import threading

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import AuditEntry, utcnow

GENESIS = "0" * 64
# Appends must be serialised: two concurrent requests reading the same "last" entry would fork the
# chain, and verification would then report tampering that never happened. On Postgres a
# transaction-scoped advisory lock (held until commit) serialises writers across threads and
# processes. SQLite (development only) relies on a process-wide lock plus its own write lock.
_AUDIT_LOCK_KEY = 0x0CA6_0A0D
_local_lock = threading.Lock()


def _digest(prev_hash: str, ts: str, username: str, role: str, shipment_id: str,
            action: str, note: str, payload: dict) -> str:
    body = json.dumps([prev_hash, ts, username, role, shipment_id, action, note, payload],
                      sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def append(db: Session, username: str, role: str, shipment_id: str, action: str, note: str = "",
           payload: dict | None = None) -> AuditEntry:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY})
        return _append(db, username, role, shipment_id, action, note, payload)
    with _local_lock:
        return _append(db, username, role, shipment_id, action, note, payload)


def _append(db: Session, username: str, role: str, shipment_id: str, action: str, note: str,
            payload: dict | None) -> AuditEntry:
    last = db.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(1)).first()
    prev = last.hash if last else GENESIS
    now = utcnow()
    ts = now.isoformat(timespec="milliseconds")
    payload = payload or {}
    h = _digest(prev, ts, username, role, shipment_id, action, note, payload)
    entry = AuditEntry(created_at=now, ts=ts, username=username, role=role, shipment_id=shipment_id,
                       action=action, note=note, payload=payload, prev_hash=prev, hash=h)
    db.add(entry)
    db.flush()
    return entry


def verify_chain(db: Session) -> dict:
    prev, n = GENESIS, 0
    for e in db.scalars(select(AuditEntry).order_by(AuditEntry.id)):
        expected = _digest(prev, e.ts, e.username, e.role, e.shipment_id, e.action, e.note, e.payload)
        if e.prev_hash != prev or e.hash != expected:
            return {"valid": False, "entries_checked": n, "broken_at_id": e.id}
        prev = e.hash
        n += 1
    return {"valid": True, "entries_checked": n, "head": prev}
