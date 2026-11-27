"""Inference side of the deployment: analyse arriving shipments and export a self-contained bundle.

    python -m cargolens.api.bundle --out data/bundle            (runs on the GPU workstation)

Architecture (DECISIONS D-021): ML inference and the web service are separate tiers. This batch
job runs the scan model and risk model where the GPU is, and writes:

    bundle/rows.jsonl         one shipment per line: record (no ground truth), analysis, risk score/factors
    bundle/ground_truth.jsonl synthetic ground truth, used ONLY for simulated inspection outcomes
    bundle/scans/<id>/*.png   rendered scan layers
    bundle/model_card.json    held-out evaluation summary shown in the app
    bundle/manifest.json      counts, versions, checksum of rows.jsonl

The cloud server only *serves* these results (see loader.py). It needs no PyTorch and no GPU, and
it never sees the raw model weights.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from .. import __version__
from ..pipeline import analyze
from ..risk.model import RiskModel
from ..synth import physics as ph
from ..vision.infer import ScanModel
from .render import render_layers


def declared_summary(decl: dict) -> str:
    return "; ".join(f"{it['description']} ({it['packages']} {it['package_type']}s)" for it in decl["items"])


def model_card(models_dir: Path) -> dict | None:
    path = models_dir / "risk_report.json"
    if not path.exists():
        return None
    report = json.loads(path.read_text())
    full = report["models"]["full"]
    return {"test_n": report["n"]["test"], "auc": full["roc_auc"], "average_precision": full["average_precision"],
            "right_flag_fires": report["flags"]["right_flag_fires"],
            "false_alarms": report["flags"]["false_alarm_rate_on_clean"],
            "budget_for_90pct_at_2pct": full["prev_0.02"]["budget_for_90pct_detection"],
            "context_only_budget_for_90pct_at_2pct": report["models"]["context_only"]["prev_0.02"]["budget_for_90pct_detection"]}


def export(data_dir: Path, models_dir: Path, out: Path, split: str = "test", limit: int | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    scan_model = ScanModel(models_dir / "unet_full.pt")
    risk = RiskModel(models_dir / "risk_xgb.json")
    records = [json.loads(line) for line in open(data_dir / "shipments.jsonl", encoding="utf-8")]
    records = [r for r in records if r["split"] == split][:limit]
    print(f"Exporting {len(records)} shipments ({split} split) -> {out}")
    t0 = time.time()
    with open(out / "rows.jsonl", "w", encoding="utf-8") as rows, open(out / "ground_truth.jsonl", "w", encoding="utf-8") as gts:
        for i in range(0, len(records), 16):
            chunk = records[i:i + 16]
            ts = [ph.uint16_to_transmission(np.asarray(Image.open(data_dir / r["scan"]["image"]))) for r in chunk]
            probs = scan_model.predict(ts)
            for r, t, p in zip(chunk, ts, probs):
                view = {k: r[k] for k in ("shipment_id", "declaration", "shipper", "consignee")}   # no ground truth
                a = analyze(view, t, p)
                rk = risk.explain(a["features"], top=8)
                render_layers(t, p, out / "scans" / r["shipment_id"])
                dec = r["declaration"]
                rows.write(json.dumps({
                    "id": r["shipment_id"], "arrival_date": dec["arrival_date"], "container_id": dec["container_id"],
                    "origin": dec["origin_country"], "regime": dec.get("regime", "commercial_import"),
                    "declared_summary": declared_summary(dec), "risk_score": rk["risk_score"],
                    "risk_probability": rk["probability"], "band": rk["band"],
                    "top_flags": [{k: f[k] for k in ("code", "severity", "title", "source")} for f in a["flags"]
                                  if f["severity"] != "info"][:4],
                    "record": view, "analysis": a, "risk": rk}) + "\n")
                gts.write(json.dumps({"id": r["shipment_id"], "data": r["ground_truth"]}) + "\n")
    card = model_card(models_dir)
    if card:
        (out / "model_card.json").write_text(json.dumps(card, indent=2))
    digest = hashlib.sha256((out / "rows.jsonl").read_bytes()).hexdigest()
    (out / "manifest.json").write_text(json.dumps({
        "shipments": len(records), "split": split, "generator_version": __version__,
        "scan_model": scan_model.name, "created_unix": int(time.time()), "rows_sha256": digest}, indent=2))
    print(f"Done in {time.time() - t0:.0f}s (rows sha256 {digest[:16]}...)")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--models", type=Path, default=Path("models"))
    ap.add_argument("--out", type=Path, default=Path("data/bundle"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args(argv)
    export(a.data, a.models, a.out, a.split, a.limit)


if __name__ == "__main__":
    main()
