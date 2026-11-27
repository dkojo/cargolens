"""Risk model wrapper: score a shipment and explain the score.

Explanations use TreeSHAP (built into XGBoost via `pred_contribs`). Each feature gets an
additive contribution in log-odds. The contributions plus a base value sum exactly to the
model's output, so the explanation is faithful, not an approximation of something else.
One-hot groups (origin country, transshipment hubs) are merged into one readable line each.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import xgboost as xgb

from .features import FEATURES


def _fmt(name: str, v: float) -> str:
    if name in ("shipper_aeo", "consignee_aeo", "unusual_for_shipper", "dominant_is_declared", "hs_text_mismatch",
                "misclassification_target", "personal_effects", "consignee_individual"):
        return "yes" if v >= 0.5 else "no"
    if name in ("undeclared_share", "declared_seen_share", "saturated_fraction", "shipper_finding_rate",
                "consignee_finding_rate", "conceal_max_prob", "goods_confidence", "commercial_share",
                "declared_duty_rate"):
        return f"{v * 100:.0f}%"
    if name == "weight_ratio":
        return f"{v:.2f}x"
    if name == "weight_z":
        return f"{v:+.1f} sigma"
    if name == "min_value_ratio":
        return f"{v:.2f}x the typical minimum"
    return f"{v:g}"


class RiskModel:
    def __init__(self, path: str | Path):
        path = Path(path)
        self.booster = xgb.Booster()
        self.booster.load_model(path)
        self.meta = json.loads(path.with_suffix(".meta.json").read_text())
        self.features: list[str] = self.meta["features"]

    def _matrix(self, rows: list[dict[str, float]]) -> xgb.DMatrix:
        return xgb.DMatrix(np.array([[r[f] for f in self.features] for r in rows], np.float32),
                           feature_names=self.features)

    def predict(self, rows: list[dict[str, float]]) -> np.ndarray:
        return self.booster.predict(self._matrix(rows))

    def band(self, p: float) -> str:
        th = self.meta["bands"]
        return "high" if p >= th["high"] else ("medium" if p >= th["medium"] else "low")

    def explain(self, row: dict[str, float], top: int = 6) -> dict:
        dm = self._matrix([row])
        p = float(self.booster.predict(dm)[0])
        contribs = self.booster.predict(dm, pred_contribs=True)[0]
        base = float(contribs[-1])
        items: dict[str, dict] = {}
        for name, c in zip(self.features, contribs[:-1]):
            if name.startswith("origin_"):
                key = "origin"
                label = next((FEATURES[f][1] for f in self.features if f.startswith("origin_") and row[f] >= 0.5), "Origin")
                value = ""
            elif name.startswith("via_"):
                key = "route"
                hubs = [FEATURES[f][1].replace("Routed via ", "") for f in self.features if f.startswith("via_") and row[f] >= 0.5]
                label, value = "Route", ("via " + ", ".join(hubs)) if hubs else "direct (no listed hubs)"
            else:
                key, label, value = name, FEATURES[name][1], _fmt(name, row[name])
            it = items.setdefault(key, {"feature": key, "label": label, "value": value,
                                        "group": FEATURES[name][0], "contribution": 0.0})
            it["contribution"] += float(c)
        ranked = sorted(items.values(), key=lambda d: -abs(d["contribution"]))
        for it in ranked:
            it["contribution"] = round(it["contribution"], 4)
            it["direction"] = "raises risk" if it["contribution"] > 0 else "lowers risk"
        return {
            "probability": round(p, 4),
            "risk_score": int(round(p * 100)),
            "band": self.band(p),
            "base_log_odds": round(base, 4),
            "top_factors": ranked[:top],
            "all_factors": ranked,
        }
