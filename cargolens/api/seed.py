"""Load a batch of 'arriving' shipments into the app: run the full pipeline, score risk, render layers.

    python -m cargolens.api.seed                    # test split (shipments no model has seen)
    python -m cargolens.api.seed --reset            # wipe the app database first

Creates demo accounts with RANDOM passwords, written to data/app/demo-credentials.txt
(git-ignored), so the repository never contains a usable password.
"""

from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

import numpy as np
from PIL import Image
from sqlalchemy import delete

from ..catalog import CATEGORIES
from ..pipeline import analyze
from ..risk.model import RiskModel
from ..synth import physics as ph
from ..vision.infer import ScanModel
from . import db as dbm
from .config import get_settings
from .render import render_layers
from .security import hash_password

DEMO_USERS = [
    ("officer", "Duty Officer 1", "officer"),
    ("officer2", "Duty Officer 2", "officer"),
    ("supervisor", "Shift Supervisor", "supervisor"),
    ("auditor", "Compliance Auditor", "auditor"),
]


def declared_summary(decl: dict) -> str:
    parts = [f"{it['description']} ({it['packages']} {it['package_type']}s)" for it in decl["items"]]
    return "; ".join(parts)


def seed(data_dir: Path, models_dir: Path, split: str, limit: int | None, reset: bool) -> None:
    settings = get_settings()
    dbm.create_all()
    db = dbm.session()
    if reset:
        for table in (dbm.AuditEntry, dbm.GroundTruth, dbm.Shipment, dbm.User):
            db.execute(delete(table))
        db.commit()

    creds = []
    for username, name, role in DEMO_USERS:
        if db.get(dbm.User, username) is None:
            pw = secrets.token_urlsafe(9)
            db.add(dbm.User(username=username, display_name=name, role=role, password_hash=hash_password(pw)))
            creds.append(f"{username:12s} {pw:16s} ({role})")
    db.commit()
    if creds:
        path = settings.app_dir / "demo-credentials.txt"
        path.write_text("CargoLens demo accounts (local only - do not share)\n\n" + "\n".join(creds) + "\n")
        print(f"Demo credentials written to {path}")

    scan_model = ScanModel(models_dir / "unet_full.pt")
    risk = RiskModel(models_dir / "risk_xgb.json")
    records = [json.loads(line) for line in open(data_dir / "shipments.jsonl", encoding="utf-8")]
    records = [r for r in records if r["split"] == split][:limit]
    print(f"Seeding {len(records)} shipments from the {split} split ...")

    for i in range(0, len(records), 16):
        chunk = records[i:i + 16]
        ts = [ph.uint16_to_transmission(np.asarray(Image.open(data_dir / r["scan"]["image"]))) for r in chunk]
        probs = scan_model.predict(ts)
        for r, t, p in zip(chunk, ts, probs):
            view = {k: r[k] for k in ("shipment_id", "declaration", "shipper", "consignee")}   # no ground truth
            a = analyze(view, t, p)
            rk = risk.explain(a["features"], top=8)
            render_layers(t, p, settings.app_dir / "scans" / r["shipment_id"])
            dec = r["declaration"]
            row = dbm.Shipment(
                id=r["shipment_id"], arrival_date=dec["arrival_date"], container_id=dec["container_id"],
                origin=dec["origin_country"], regime=dec.get("regime", "commercial_import"),
                declared_summary=declared_summary(dec), risk_score=rk["risk_score"],
                risk_probability=rk["probability"], band=rk["band"], status="pending",
                top_flags=[{k: f[k] for k in ("code", "severity", "title", "source")} for f in a["flags"]
                           if f["severity"] != "info"][:4],
                record=view, analysis=a, risk=rk)
            db.merge(row)
            db.merge(dbm.GroundTruth(shipment_id=r["shipment_id"], data=r["ground_truth"]))
        db.commit()
        print(f"  {min(i + 16, len(records))}/{len(records)}", flush=True)
    db.close()
    print("Done.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--models", type=Path, default=Path("models"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args(argv)
    seed(a.data, a.models, a.split, a.limit, a.reset)


if __name__ == "__main__":
    main()
