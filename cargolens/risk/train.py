"""Train the risk ranker, run the ablation study and write an evaluation report.

    python -m cargolens.risk.train

Models compared on the held-out TEST split (never used for any choice):
  random            - inspect at random (what a budget alone buys)
  rules_only        - count of mismatch flags weighted by severity (transparent, no ML ranking)
  context_only      - XGBoost on trader/route context only (like manifest-based targeting today)
  scan_paper        - XGBoost on scan + declaration evidence, no trader context
  full              - XGBoost on everything (the deployed model)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import xgboost as xgb

from .features import FEATURE_NAMES, FEATURES
from .metrics import per_type_detection, summary

SEV_POINTS = {"high": 3.0, "medium": 2.0, "low": 1.0, "info": 0.25}


def load(data_dir: Path):
    gt = {}
    for line in open(data_dir / "shipments.jsonl", encoding="utf-8"):
        r = json.loads(line)
        gt[r["shipment_id"]] = r["ground_truth"]
    rows = [json.loads(line) for line in open(data_dir / "analysis.jsonl", encoding="utf-8")]
    for a in rows:
        a["_y"] = int(gt[a["shipment_id"]]["is_irregular"])
        a["_type"] = gt[a["shipment_id"]]["irregularity_type"]
    return rows


def matrix(rows: list[dict], feats: list[str]) -> np.ndarray:
    return np.array([[r["features"][f] for f in feats] for r in rows], np.float32)


def fit(train: list[dict], val: list[dict], feats: list[str], seed: int = 0) -> tuple[xgb.Booster, dict]:
    params = {
        "objective": "binary:logistic", "eval_metric": "logloss", "eta": 0.05, "max_depth": 4,
        "min_child_weight": 3, "subsample": 0.85, "colsample_bytree": 0.85, "lambda": 2.0, "seed": seed,
        # Monotone constraints (DECISIONS D-013): stronger evidence can never LOWER risk. This
        # keeps the model's behaviour consistent with officer intuition and easier to defend.
        "monotone_constraints": "(" + ",".join(str(FEATURES[f][2]) for f in feats) + ")",
    }
    dtr = xgb.DMatrix(matrix(train, feats), label=[r["_y"] for r in train], feature_names=feats)
    dva = xgb.DMatrix(matrix(val, feats), label=[r["_y"] for r in val], feature_names=feats)
    booster = xgb.train(params, dtr, num_boost_round=2000, evals=[(dva, "val")],
                        early_stopping_rounds=80, verbose_eval=False)
    return booster, params


def predict(b: xgb.Booster, rows: list[dict], feats: list[str]) -> np.ndarray:
    return b.predict(xgb.DMatrix(matrix(rows, feats), feature_names=feats),
                     iteration_range=(0, b.best_iteration + 1))


def rules_score(rows: list[dict]) -> np.ndarray:
    # Small tie-breaker from the weight z-score so equal flag counts are still ordered.
    return np.array([sum(SEV_POINTS[f["severity"]] for f in r["flags"]) + 0.01 * np.tanh(r["features"]["weight_z"])
                     for r in rows])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--out", type=Path, default=Path("models"))
    a = ap.parse_args(argv)

    rows = load(a.data)
    split = {s: [r for r in rows if r["split"] == s] for s in ("train", "val", "test")}
    y_test = np.array([r["_y"] for r in split["test"]])
    types_test = np.array([r["_type"] for r in split["test"]])

    groups = {
        "context_only": [f for f in FEATURE_NAMES if FEATURES[f][0] == "context"],
        "scan_paper": [f for f in FEATURE_NAMES if FEATURES[f][0] in ("scan", "paper")],
        "full": FEATURE_NAMES,
    }
    rng = np.random.default_rng(0)
    scores = {"random": rng.random(len(y_test)), "rules_only": rules_score(split["test"])}
    boosters = {}
    for name, feats in groups.items():
        b, params = fit(split["train"], split["val"], feats)
        boosters[name] = (b, feats, params)
        scores[name] = predict(b, split["test"], feats)

    report = {"n": {k: len(v) for k, v in split.items()},
              "test_prevalence": float(y_test.mean()), "models": {}}
    for name, sc in scores.items():
        report["models"][name] = {**summary(y_test, sc),
                                  "per_type_detection_at_10pct": per_type_detection(types_test, y_test, sc, 0.10),
                                  "per_type_detection_at_20pct": per_type_detection(types_test, y_test, sc, 0.20)}

    # Flag-level accuracy on test: for each irregularity type, how often the RIGHT flag fires.
    expected = {"misdeclared_goods": {"GOODS_MISMATCH", "DECLARED_GOODS_NOT_SEEN"},
                "underdeclared_weight": {"WEIGHT_EXCESS"},
                "concealment": {"CONCEALMENT_SUSPECTED"},
                "undeclared_items": {"UNDECLARED_GOODS", "WEIGHT_EXCESS"},
                "hs_misclassification": {"HS_DESCRIPTION_MISMATCH"},
                "commercial_in_personal_effects": {"COMMERCIAL_QUANTITY", "REPEAT_RELIEF_PATTERN"}}
    flag_hits, false_alarms = {}, {}
    for t, codes in expected.items():
        sub = [r for r in split["test"] if r["_type"] == t]
        flag_hits[t] = round(float(np.mean([any(f["code"] in codes for f in r["flags"]) for r in sub])), 3)
    clean = [r for r in split["test"] if r["_y"] == 0]
    for code in ("GOODS_MISMATCH", "UNDECLARED_GOODS", "DECLARED_GOODS_NOT_SEEN", "WEIGHT_EXCESS",
                 "CONCEALMENT_SUSPECTED", "VALUE_LOW", "HS_DESCRIPTION_MISMATCH", "COMMERCIAL_QUANTITY",
                 "REPEAT_RELIEF_PATTERN", "FREQUENT_RELIEF_CLAIMS"):
        false_alarms[code] = round(float(np.mean([any(f["code"] == code for f in r["flags"]) for r in clean])), 4)
    report["flags"] = {"right_flag_fires": flag_hits, "false_alarm_rate_on_clean": false_alarms}

    # Keep the ablation models too, so the evaluation can score every strategy on any dataset.
    a.out.mkdir(parents=True, exist_ok=True)
    for vname in ("context_only", "scan_paper"):
        vb, vfeats, _ = boosters[vname]
        vb[: vb.best_iteration + 1].save_model(a.out / f"risk_{vname}.json")
        (a.out / f"risk_{vname}.meta.json").write_text(json.dumps({"features": vfeats}, indent=2))

    # Save the deployed model with score bands set on VALIDATION (top 10% = high, next 15% = medium).
    b, feats, params = boosters["full"]
    best = b[: b.best_iteration + 1]
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "risk_xgb.json"
    best.save_model(path)
    val_p = predict(b, split["val"], feats)
    bands = {"high": float(np.quantile(val_p, 0.90)), "medium": float(np.quantile(val_p, 0.75))}
    importance = best.get_score(importance_type="total_gain")
    meta = {"features": feats, "params": params, "best_iteration": int(b.best_iteration), "bands": bands,
            "band_definition": "high = riskiest 10% of validation shipments, medium = next 15%",
            "feature_importance_total_gain": dict(sorted(importance.items(), key=lambda kv: -kv[1]))}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    (a.out / "risk_report.json").write_text(json.dumps(report, indent=2))

    # Console summary.
    print(f"Test set: n={len(y_test)}, prevalence {y_test.mean():.1%}")
    print(f"{'model':14s} {'AUC':>6s} {'AP':>6s} | detection @10% / @20% budget | budget for 90% det. (native, at 2% prev.)")
    for name, m in report["models"].items():
        d10, d20 = m["native"]["budgets"][1]["detection_rate"], m["native"]["budgets"][2]["detection_rate"]
        print(f"{name:14s} {m['roc_auc']:6.3f} {m['average_precision']:6.3f} | {d10:6.1%} / {d20:6.1%}"
              f"                 | {m['native']['budget_for_90pct_detection']:6.1%}, {m['prev_0.02']['budget_for_90pct_detection']:6.1%}")
    print("Per-type detection @20% (full):", report["models"]["full"]["per_type_detection_at_20pct"])
    print("Right flag fires:", flag_hits)
    print("False alarms on clean:", false_alarms)
    print(f"Saved {path} (+ .meta.json), report -> {a.out / 'risk_report.json'}")


if __name__ == "__main__":
    main()
