"""Train a candidate risk model, choose it on VALIDATION data, and export it as a release file.

    python -m cargolens.risk.release --version r2
    python -m cargolens.risk.release --version r3 --features context_only     (a deliberately weak model)

Writes data/releases/risk-<sha256 prefix>.json.gz: one score, band and explanation per shipment in data/bundle,
for the API to serve beside the baseline (cargolens/api/risk_release.py). The test split is only scored here,
never used to choose: selection uses validation log loss, and bands are validation quantiles as for the baseline.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import xgboost as xgb

from .features import FEATURE_NAMES, FEATURES
from .model import RiskModel
from .train import load, matrix

# Small grid around the baseline's settings (depth 4, eta 0.05, lambda 2)
GRID = [{"max_depth": d, "eta": e, "lambda": lam} for d in (3, 4) for e in (0.03, 0.05) for lam in (2.0, 5.0)]


def train(rows: list[dict], feats: list[str]) -> tuple[xgb.Booster, dict]:
    parts = {}
    for split in ("train", "val"):
        sub = [r for r in rows if r["split"] == split]
        parts[split] = xgb.DMatrix(matrix(sub, feats), label=[r["_y"] for r in sub], feature_names=feats)
    best = None
    for g in GRID:
        params = {"objective": "binary:logistic", "eval_metric": "logloss", "min_child_weight": 3, "subsample": 0.85,
                  "colsample_bytree": 0.85, "seed": 1, **g,
                  "monotone_constraints": "(" + ",".join(str(FEATURES[f][2]) for f in feats) + ")"}
        b = xgb.train(params, parts["train"], num_boost_round=3000, evals=[(parts["val"], "val")],
                      early_stopping_rounds=80, verbose_eval=False)
        if best is None or b.best_score < best[0].best_score:
            best = (b, params)
    b, params = best
    booster = b[: b.best_iteration + 1]
    p = booster.predict(parts["val"])
    meta = {"features": feats, "params": params, "val_logloss": round(float(b.best_score), 5),
            "bands": {"high": float(np.quantile(p, 0.90)), "medium": float(np.quantile(p, 0.75))}}
    return booster, meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--features", choices=["full", "context_only"], default="full")
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--bundle", type=Path, default=Path("data/bundle"))
    ap.add_argument("--out", type=Path, default=Path("data/releases"))
    a = ap.parse_args(argv)

    feats = [f for f in FEATURE_NAMES if a.features == "full" or FEATURES[f][0] == "context"]
    booster, meta = train(load(a.data), feats)
    a.out.mkdir(parents=True, exist_ok=True)
    model_path = a.out / f"{a.version}.json"
    booster.save_model(model_path)
    model_path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    model = RiskModel(model_path)

    features = {r["shipment_id"]: r["features"] for r in load(a.data)}
    rows = []
    for line in (a.bundle / "rows.jsonl").read_text(encoding="utf-8").splitlines():
        shipment = json.loads(line)["id"]
        rk = model.explain(features[shipment], top=8)
        # The score is derived from the rounded probability, so the two always agree
        rk["risk_score"] = round(rk["probability"] * 100)
        rows.append({"id": shipment, "risk_score": rk["risk_score"], "risk_probability": float(rk["probability"]),
                     "band": rk["band"], "risk": rk})
    card = {"features": a.features, "params": meta["params"], "val_logloss": meta["val_logloss"], "bands": meta["bands"],
            "selected_on": "validation log loss", "created": date.today().isoformat(),
            "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest()}
    raw = gzip.compress(json.dumps({"version": a.version, "card": card, "rows": rows}).encode(), mtime=0)
    sha = hashlib.sha256(raw).hexdigest()
    (a.out / f"risk-{sha[:16]}.json.gz").write_bytes(raw)
    print(f"{a.version}: {len(rows)} shipments, {len(raw) / 1024:.0f} KiB, validation log loss {meta['val_logloss']}, "
          f"depth {meta['params']['max_depth']}, eta {meta['params']['eta']}, lambda {meta['params']['lambda']}")
    print(f"sha256: {sha}")


if __name__ == "__main__":
    main()
