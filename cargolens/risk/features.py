"""Risk-model features. Each one has a human label so SHAP contributions can be read as sentences.

Groups (used for the ablation study in the evaluation, i.e. how much each source adds):
  scan     - evidence from the scan (physics weight check + scan model)
  paper    - evidence from the declaration itself
  context  - who is shipping, from where, by which route
"""

from __future__ import annotations

from ..synth.context import COUNTRIES, HUBS

# name -> (group, human label, monotone direction: +1 more = riskier, -1 more = safer, 0 free)
FEATURES: dict[str, tuple[str, str, int]] = {
    "weight_z": ("scan", "Scan weight above declared (sigma)", +1),
    "weight_ratio": ("scan", "Scan weight / declared weight", 0),
    "saturated_fraction": ("scan", "Share of load too dense to see through", 0),
    "undeclared_share": ("scan", "Share of cargo not matching declared goods", +1),
    "declared_seen_share": ("scan", "Share of cargo matching declared goods", -1),
    "dominant_is_declared": ("scan", "Main goods in scan are on the declaration", -1),
    "goods_confidence": ("scan", "Scan model confidence", 0),
    "conceal_max_prob": ("scan", "Peak concealment probability", +1),
    "conceal_area_px": ("scan", "Area of suspected concealment", +1),
    "min_value_ratio": ("paper", "Declared value vs typical for the goods", -1),
    "n_items": ("paper", "Number of declaration lines", 0),
    "unusual_for_shipper": ("paper", "Goods unusual for this shipper", +1),
    "hs_text_mismatch": ("paper", "Description contradicts the HS code", +1),
    "misclassification_target": ("paper", "Declared code is a common misclassification target", 0),
    "max_duty_gap_pct": ("paper", "Duty gap to the commonly confused code (pts)", 0),
    "declared_duty_rate": ("paper", "Effective duty rate declared", 0),
    "personal_effects": ("paper", "Declared under personal-effects relief", 0),
    "commercial_units": ("scan", "Identical commercial packages in personal effects", +1),
    "commercial_share": ("scan", "Commercial goods share in personal effects", +1),
    "shipper_years": ("context", "Shipper years trading", 0),
    "shipper_aeo": ("context", "Shipper is a trusted trader (AEO)", -1),
    "shipper_prior_inspections": ("context", "Shipper prior inspections", 0),
    "shipper_prior_findings": ("context", "Shipper prior findings", +1),
    "shipper_finding_rate": ("context", "Shipper past finding rate", +1),
    "consignee_years": ("context", "Consignee years trading", 0),
    "consignee_aeo": ("context", "Consignee is a trusted trader (AEO)", -1),
    "consignee_finding_rate": ("context", "Consignee past finding rate", +1),
    "consignee_individual": ("context", "Consignee is a private individual", 0),
    "relief_claims_12m": ("context", "Personal-effects claims by importer (12 months)", +1),
    "n_transshipments": ("context", "Number of transshipment ports", 0),
    **{f"via_{h.split()[-1].lower()}": ("context", f"Routed via {h}", 0) for h in HUBS},
    **{f"origin_{c.lower()}": ("context", f"Origin: {c}", 0) for c in COUNTRIES},
}
FEATURE_NAMES = list(FEATURES)


def _rate(t: dict) -> float:
    # Smoothed finding rate: (findings + 1) / (inspections + 10). This keeps traders with a
    # handful of inspections from looking extreme by luck.
    return (t["prior_findings"] + 1) / (t["prior_inspections"] + 10)


def build_features(record: dict, decl: dict, weight: dict, scan: dict, mismatch: dict) -> dict[str, float]:
    s, c, d = record["shipper"], record["consignee"], record["declaration"]
    f = {
        "weight_z": weight["z"],
        "weight_ratio": weight["ratio"],
        "saturated_fraction": weight["saturated_fraction"],
        "undeclared_share": mismatch["summary"]["undeclared_share"],
        "declared_seen_share": mismatch["summary"]["declared_seen_share"],
        "dominant_is_declared": float(mismatch["summary"]["dominant_is_declared"]),
        "goods_confidence": scan["goods_confidence"],
        "conceal_max_prob": scan["concealment"]["max_prob"],
        "conceal_area_px": float(scan["concealment"]["area_px"]),
        "min_value_ratio": decl["min_value_ratio"],
        "n_items": float(len(d["items"])),
        "unusual_for_shipper": float(decl["unusual_for_shipper"]),
        "hs_text_mismatch": float(decl["hs_text_mismatch"]),
        "misclassification_target": float(decl["misclassification_target"]),
        "max_duty_gap_pct": decl["max_duty_gap_pct"],
        "declared_duty_rate": d.get("total_declared_duty_usd", 0.0) / max(1.0, d["total_customs_value_usd"]),
        "personal_effects": float(decl["regime"] == "personal_effects_relief"),
        "commercial_units": mismatch["summary"]["commercial_units_max"],
        "commercial_share": mismatch["summary"]["commercial_share"],
        "shipper_years": float(s["years_trading"]),
        "shipper_aeo": float(s["aeo_certified"]),
        "shipper_prior_inspections": float(s["prior_inspections"]),
        "shipper_prior_findings": float(s["prior_findings"]),
        "shipper_finding_rate": _rate(s),
        "consignee_years": float(c["years_trading"]),
        "consignee_aeo": float(c["aeo_certified"]),
        "consignee_finding_rate": _rate(c),
        "consignee_individual": float(c.get("kind") == "individual"),
        "relief_claims_12m": float(c.get("personal_declarations_12m", 0)),
        "n_transshipments": float(len(d["transshipment_ports"])),
    }
    for h in HUBS:
        f[f"via_{h.split()[-1].lower()}"] = float(h in d["transshipment_ports"])
    for ctry in COUNTRIES:
        f[f"origin_{ctry.lower()}"] = float(d["origin_country"] == ctry)
    return {k: float(f[k]) for k in FEATURE_NAMES}
