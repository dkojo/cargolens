"""Release gate: may this risk model be shown to officers?

    python -m cargolens.api.gate --model r2

Argo Rollouts runs this as the first canary step, before any pod serves the new model. The candidate is compared
with the BASELINE, not with whatever is live, so a series of small losses cannot add up unnoticed. The verdict is
stored with the release (API pods refuse an unapproved one) and sealed in the audit trail.

Simulation only: "irregular" comes from the synthetic ground truth. A real deployment would use past inspection
results, which are delayed and biased towards what was inspected. The figures here are an operational check and
not dissertation results: the served shipments are the test split, so selecting models with this gate would make
test figures optimistic. Candidates are chosen on validation data (cargolens.risk.release).
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from . import db as dbm
from .config import get_settings
from .db import GroundTruth, ModelScore, RiskRelease, Shipment
from .risk_release import problems

# Fixed before the first candidate was scored.
MAX_AUC_DROP = 0.01          # ranking quality
MAX_DETECTION_DROP = 0.02    # irregular shipments caught when the top 20% are inspected
MIN_OVERLAP = 0.70           # share of the baseline's top 25% that stays in the top 25%
MAX_HIGH_SHARE = 0.30        # a model that calls everything "high" gives officers nothing to prioritise


def auc(y: list[int], s: list[float]) -> float:
    """ROC AUC from ranks (ties share their mean rank). No ML library in the serving image."""
    order = sorted(range(len(s)), key=lambda i: s[i])
    ranks, i = [0.0] * len(s), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and s[order[j + 1]] == s[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(y)
    neg = len(y) - pos
    if not pos or not neg:
        raise ValueError("needs both irregular and clean shipments")
    return (sum(r for r, v in zip(ranks, y) if v) - pos * (pos + 1) / 2) / (pos * neg)


def top(ids: list[str], s: list[float], share: float) -> set[str]:
    k = max(1, round(len(ids) * share))
    return {ids[i] for i in sorted(range(len(ids)), key=lambda i: (-s[i], ids[i]))[:k]}


def evaluate(ids: list[str], y: list[int], base: list[float], cand: list[float], bands: list[str]) -> dict:
    irregular = {i for i, v in zip(ids, y) if v}

    def detection(s: list[float]) -> float:
        return len(top(ids, s, 0.20) & irregular) / len(irregular)

    figures = {"auc": auc(y, cand), "baseline_auc": auc(y, base),
               "detection_at_20pct": detection(cand), "baseline_detection_at_20pct": detection(base),
               "top25_overlap": len(top(ids, cand, 0.25) & top(ids, base, 0.25)) / len(top(ids, base, 0.25)),
               "high_share": bands.count("high") / len(bands)}
    checks = {"auc": figures["auc"] >= figures["baseline_auc"] - MAX_AUC_DROP,
              "detection": figures["detection_at_20pct"] >= figures["baseline_detection_at_20pct"] - MAX_DETECTION_DROP,
              "overlap": figures["top25_overlap"] >= MIN_OVERLAP,
              "bands": 0 < figures["high_share"] <= MAX_HIGH_SHARE}
    return {"passed": all(checks.values()), "checks": checks, "simulated": True,
            "n": len(ids), **{k: round(v, 4) for k, v in figures.items()}}


def run(db: Session, version: str) -> dict:
    """Evaluate a loaded release, store the verdict and audit it."""
    rel = db.get(RiskRelease, version)
    if rel is None:
        raise SystemExit("This release is not loaded: nothing to evaluate, so it stays blocked.")
    scores = {m.shipment_id: m for m in db.scalars(select(ModelScore).where(ModelScore.version == version))}
    truth = {g.shipment_id: g.data for g in db.scalars(select(GroundTruth))}
    base = {s.id: s.risk_probability for s in db.scalars(select(Shipment))}
    ids = sorted(base)
    if set(scores) != set(ids) or set(truth) != set(ids):
        report = {"passed": False, "checks": {"complete": False}, "n": len(ids)}
    elif any(problems({"risk_probability": m.risk_probability, "risk_score": m.risk_score, "band": m.band,
                       "risk": m.risk}) for m in scores.values()):
        report = {"passed": False, "checks": {"sound": False}, "n": len(ids)}
    else:
        report = evaluate(ids, [int(bool(truth[i]["is_irregular"])) for i in ids], [base[i] for i in ids],
                          [scores[i].risk_probability for i in ids], [scores[i].band for i in ids])
    rel.approved, rel.gate = report["passed"], report
    audit.append(db, "(gate)", "system", "(model)", "model_approved" if report["passed"] else "model_rejected",
                 "", {"risk_model": version, "sha256": rel.sha256, **report})
    db.commit()
    return report


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="", help="release version; empty = the baseline, which needs no gate")
    version = ap.parse_args(argv).model
    if not version:
        print("Baseline model: no gate.")
        return
    if not get_settings().simulation:
        raise SystemExit("The gate needs simulation mode: there is no other ground truth in this proof of concept.")
    dbm.create_all()
    db = dbm.session()
    try:
        report = run(db, version)
    finally:
        db.close()
    print(json.dumps({"risk_model": version, **report}, indent=2))
    if not report["passed"]:
        raise SystemExit("Rejected: " + ", ".join(k for k, ok in report["checks"].items() if not ok))


if __name__ == "__main__":
    main()
