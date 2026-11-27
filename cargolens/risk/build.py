"""Run the full pipeline over every shipment and store the evidence (input to risk-model training).

    python -m cargolens.risk.build

Model routing (cross-fitting, DECISIONS D-012):
  train shipments in fold A -> analysed by the fold-B model (which never saw them), and vice versa
  val / test shipments      -> analysed by the full model (as in deployment)
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from ..pipeline import analyze
from ..synth import physics as ph
from ..vision.data import load_records
from ..vision.infer import ScanModel


def build(data_dir: Path, models_dir: Path, out_name: str = "analysis.jsonl", batch: int = 16) -> Path:
    full = ScanModel(models_dir / "unet_full.pt")
    fold_a = ScanModel(models_dir / "unet_foldA.pt")
    fold_b = ScanModel(models_dir / "unet_foldB.pt")
    records = load_records(data_dir)

    def route(r: dict) -> ScanModel:
        if r["split"] != "train":
            return full
        if r["shipment_id"] in fold_a.train_ids:
            return fold_b
        if r["shipment_id"] in fold_b.train_ids:
            return fold_a
        raise ValueError(f"{r['shipment_id']} is in neither fold")

    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(route(r).name, []).append(r)
    models = {m.name: m for m in (full, fold_a, fold_b)}

    out = data_dir / out_name
    t0, done = time.time(), 0
    results: dict[str, dict] = {}
    for name, recs in groups.items():
        model = models[name]
        for i in range(0, len(recs), batch):
            chunk = recs[i:i + batch]
            ts = [ph.uint16_to_transmission(np.asarray(Image.open(data_dir / r["scan"]["image"]))) for r in chunk]
            probs = model.predict(ts)
            for r, t, p in zip(chunk, ts, probs):
                a = analyze(r, t, p)
                a.update(split=r["split"], scan_model=name)
                results[r["shipment_id"]] = a
            done += len(chunk)
            if done % 800 < batch:
                print(f"  {done}/{len(records)}  ({time.time() - t0:.0f}s)", flush=True)
    with open(out, "w", encoding="utf-8") as fh:
        for r in records:                       # keep original (chronological) order
            fh.write(json.dumps(results[r["shipment_id"]]) + "\n")
    print(f"Wrote {len(records)} analyses -> {out} in {time.time() - t0:.0f}s")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--models", type=Path, default=Path("models"))
    a = ap.parse_args(argv)
    build(a.data, a.models)


if __name__ == "__main__":
    main()
