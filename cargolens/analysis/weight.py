"""Physics weight check: scan-estimated cargo mass vs. declared gross weight. No machine learning.

The estimator's uncertainty is measured on clean training shipments (see
`calibrate_weight_uncertainty`). It is not assumed, so the tolerance is evidence-based and
can be quoted to an officer.
"""

from __future__ import annotations

import math

import numpy as np

from ..synth import physics as ph
from .flags import Flag

# Relative 1-sigma errors. ESTIMATE_REL_SD was measured on clean v1 training scans
# (python -m cargolens.analysis.weight); DECLARED_REL_SD reflects normal declaration rounding.
ESTIMATE_REL_SD = 0.053     # measured 27 Nov 2026: n=2076, sd 5.2%, robust sd 5.3%, median bias +0.9%
DECLARED_REL_SD = 0.030
Z_FLAG, Z_HIGH = 2.5, 4.0
SATURATION_CAVEAT = 0.05     # above this saturated share, the scan estimate is only a lower bound


def weight_check(t: np.ndarray, declared_kg: float) -> dict:
    est = ph.estimate_cargo_mass_kg(t)
    m = est["mass_kg"]
    rel_sd = math.hypot(ESTIMATE_REL_SD, DECLARED_REL_SD)
    sigma = max(50.0, declared_kg * rel_sd)
    z = (m - declared_kg) / sigma
    ratio = m / max(1.0, declared_kg)
    lower_bound = est["saturated_fraction"] > SATURATION_CAVEAT
    flags: list[Flag] = []
    evidence = {
        "scan_estimate_kg": round(m), "declared_kg": round(declared_kg),
        "difference_pct": round((ratio - 1) * 100, 1), "z_score": round(z, 2),
        "tolerance_pct_1sd": round(rel_sd * 100, 1),
        "saturated_fraction": round(est["saturated_fraction"], 3),
    }
    if z > Z_FLAG:
        caveat = (" Part of the load saturates the detector, so the true weight may be even higher."
                  if lower_bound else "")
        flags.append(Flag(
            "WEIGHT_EXCESS", "high" if z > Z_HIGH else "medium", "physics", "Cargo heavier than declared",
            f"The scan indicates about {m:,.0f} kg of cargo, {abs(ratio - 1) * 100:.0f}% more than the "
            f"{declared_kg:,.0f} kg declared. Normal measurement and declaration error is about "
            f"±{rel_sd * 100:.0f}%, so a gap this large is unlikely to be chance ({z:.1f} sigma).{caveat}",
            evidence))
    elif z < -Z_FLAG * 1.2 and not lower_bound:
        flags.append(Flag(
            "WEIGHT_DEFICIT", "low", "physics", "Cargo lighter than declared",
            f"The scan indicates about {m:,.0f} kg, {abs(ratio - 1) * 100:.0f}% less than the {declared_kg:,.0f} kg "
            f"declared. This is rarely a fraud pattern on its own; it can reflect a declaration error or "
            f"goods missing from the container.",
            evidence))
    return {"scan_estimate_kg": m, "ratio": ratio, "z": z, "lower_bound": lower_bound,
            "saturated_fraction": est["saturated_fraction"], "evidence": evidence, "flags": flags}


def calibrate_weight_uncertainty(data_dir: str = "data/synthetic/v1") -> dict:
    """Measure the estimator's relative error on clean TRAIN shipments (true mass known)."""
    import json
    from pathlib import Path
    from PIL import Image
    d = Path(data_dir)
    errs = []
    for line in open(d / "shipments.jsonl", encoding="utf-8"):
        r = json.loads(line)
        gt = r["ground_truth"]
        if r["split"] != "train" or gt["is_irregular"]:
            continue
        t = ph.uint16_to_transmission(np.asarray(Image.open(d / r["scan"]["image"])))
        est = ph.estimate_cargo_mass_kg(t)
        if est["saturated_fraction"] <= SATURATION_CAVEAT:
            errs.append(est["mass_kg"] / gt["true_mass_kg"] - 1)
    e = np.array(errs)
    robust_sd = 1.4826 * np.median(np.abs(e - np.median(e)))
    return {"n": len(e), "median_error": float(np.median(e)), "sd": float(e.std()), "robust_sd": float(robust_sd)}


if __name__ == "__main__":
    print(calibrate_weight_uncertainty())
