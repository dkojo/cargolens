"""Tamper-evident audit trail.

Each entry stores the SHA-256 of its own content plus the previous entry's hash. Changing,
deleting or reordering any past entry breaks every hash after it, and `verify_chain` reports
exactly where. This is the same idea as a blockchain ledger, without the distributed part. It is
enough to show an auditor that the decision record has not been edited after the fact.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import AuditEntry, utcnow

GENESIS = "0" * 64


def _digest(prev_hash: str, ts: str, username: str, role: str, shipment_id: str,
            action: str, note: str, payload: dict) -> str:
    body = json.dumps([prev_hash, ts, username, role, shipment_id, action, note, payload],
                      sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def append(db: Session, username: str, role: str, shipment_id: str, action: str, note: str = "",
           payload: dict | None = None) -> AuditEntry:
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
