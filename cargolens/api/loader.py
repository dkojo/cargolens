"""Serving side of the deployment: load an exported bundle into the app database. No PyTorch needed.

    python -m cargolens.api.loader data/bundle --reset [--credentials-out FILE]

Verifies the bundle checksum, copies the scan layers into CARGOLENS_APP_DIR, upserts shipments and
ground truth, and creates the demo accounts with RANDOM passwords. Passwords are printed to a file
only (default <app_dir>/demo-credentials.txt). On AWS, the bootstrap script moves that file into
SSM Parameter Store (encrypted) and deletes it from disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import shutil
from pathlib import Path

from sqlalchemy import delete, text

from . import db as dbm
from .config import get_settings
from .security import hash_password

DEMO_USERS = [
    ("officer", "Duty Officer 1", "officer"),
    ("officer2", "Duty Officer 2", "officer"),
    ("supervisor", "Shift Supervisor", "supervisor"),
    ("auditor", "Compliance Auditor", "auditor"),
]


def load(bundle: Path, reset: bool = False, credentials_out: Path | None = None) -> dict:
    settings = get_settings()
    manifest = json.loads((bundle / "manifest.json").read_text())
    digest = hashlib.sha256((bundle / "rows.jsonl").read_bytes()).hexdigest()
    if digest != manifest["rows_sha256"]:
        raise SystemExit("Bundle checksum mismatch: rows.jsonl was altered or truncated. Refusing to load.")

    dbm.create_all()
    db = dbm.session()
    if reset:
        for table in (dbm.AuditEntry, dbm.RevokedToken, dbm.GroundTruth, dbm.Shipment, dbm.User):
            db.execute(delete(table))
        if db.get_bind().dialect.name == "postgresql":
            # A fresh audit trail should start at entry #1, not continue the old numbering.
            db.execute(text("ALTER SEQUENCE IF EXISTS audit_log_id_seq RESTART WITH 1"))
        db.commit()

    creds = []
    for username, name, role in DEMO_USERS:
        if db.get(dbm.User, username) is None:
            pw = secrets.token_urlsafe(12)
            db.add(dbm.User(username=username, display_name=name, role=role, password_hash=hash_password(pw)))
            creds.append(f"{username:12s} {pw:20s} ({role})")
    db.commit()

    scans_dst = settings.app_dir / "scans"
    if (bundle / "scans").resolve() != scans_dst.resolve():
        shutil.copytree(bundle / "scans", scans_dst, dirs_exist_ok=True)
    if (bundle / "model_card.json").exists():
        shutil.copy(bundle / "model_card.json", settings.app_dir / "model_card.json")

    n = 0
    with open(bundle / "rows.jsonl", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            db.merge(dbm.Shipment(status="pending", **r))
            n += 1
    with open(bundle / "ground_truth.jsonl", encoding="utf-8") as fh:
        for line in fh:
            g = json.loads(line)
            db.merge(dbm.GroundTruth(shipment_id=g["id"], data=g["data"]))
    db.commit()
    db.close()

    if creds:
        path = credentials_out or settings.app_dir / "demo-credentials.txt"
        path.write_text("CargoLens demo accounts (keep private)\n\n" + "\n".join(creds) + "\n")
        print(f"Demo credentials written to {path}")
    print(f"Loaded {n} shipments from {bundle} (sha256 {digest[:16]}...)")
    return {"shipments": n, "new_users": len(creds)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle", type=Path)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--credentials-out", type=Path, default=None)
    a = ap.parse_args(argv)
    load(a.bundle, a.reset, a.credentials_out)


if __name__ == "__main__":
    main()
