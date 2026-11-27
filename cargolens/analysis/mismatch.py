"""Mismatch engine: compares what the scan shows with what was declared, and explains every gap.

Inputs come from three independent sources, kept separate so the officer can see each one:
  - declaration parser (rules)  -> what was claimed
  - physics weight check         -> how heavy the load really is
  - scan model summary (ML)      -> what goods appear where, and possible concealments

Two regimes are judged differently:
  - commercial imports: the scanned goods should be the declared goods
  - personal-effects relief: household goods legitimately contain a bit of everything, so the
    question becomes "is there a COMMERCIAL QUANTITY of identical goods?" plus the importer's
    claim history (DECISIONS D-016)

Thresholds are named constants. They were chosen on the VALIDATION split, never on the test split.
"""

from __future__ import annotations

import numpy as np

from ..catalog import CATEGORIES
from ..synth import physics as ph
from .flags import Flag, sort_flags

DOMINANT_SHARE = 0.50          # undeclared goods making up >= 50% of scanned cargo mass -> misdeclaration
UNDECLARED_SHARE = 0.15        # undeclared goods >= 15% of cargo mass -> undeclared items
UNDECLARED_AREA_SHARE = 0.25   # ...or >= 25% of the loaded area (light goods behind heavy goods weigh little)
DECLARED_MISSING_SHARE = 0.05  # a declared line (>=30% of declared weight) seen in < 5% of cargo
DECLARED_PRESENT_SHARE = 0.20  # declared goods >= 20% of cargo mass count as "present"
CONFIDENT = 0.5                # below this model confidence a goods flag is downgraded to medium
CONCEAL_MEDIUM, CONCEAL_HIGH = 0.5, 0.8
COMMERCIAL_UNITS = 12          # personal effects: this many identical packages is not personal use
COMMERCIAL_SHARE = 0.30        # ...or commercial goods making up this share of the cargo mass
PE = "personal_effects"


def _lab(cat: str) -> str:
    return CATEGORIES[cat].label.lower()


def estimate_duty(category: str, mass_kg: float) -> float:
    """Rough duty at stake if goods of `category` and this mass were imported undeclared.

    Uses the middle of the typical value range and the average duty of the category's usual
    HS lines. This is an order-of-magnitude figure for prioritising, clearly labelled as an estimate.
    """
    c = CATEGORIES[category]
    lo, hi = c.value_usd_per_kg
    duty = float(np.mean([ln.duty_pct for ln in c.primary_lines]))
    return mass_kg * (lo + hi) / 2 * duty / 100


def _where(s0: dict) -> str:
    pos = (s0["x0"] - ph.INT_LEFT) * ph.PX_W_CM / 100
    if pos < 0.5:
        return " It is loaded at the nose (front wall) of the container, behind the declared goods."
    if pos < 3:
        return f" It starts {pos:.1f} m from the nose of the container, behind the declared goods."
    return f" It starts {pos:.1f} m from the nose of the container."


def compare(decl: dict, weight: dict, scan: dict) -> dict:
    flags: list[Flag] = list(decl["flags"]) + list(weight["flags"])
    declared = set(decl["declared_categories"])
    comp = scan["composition_by_mass"]
    sections = scan["sections"]
    personal = decl.get("regime") == "personal_effects_relief"

    def section_boxes(cats: set[str]) -> list[list[int]]:
        return [[ph.INT_TOP, ph.INT_BOTTOM, s["x0"], s["x1"]] for s in sections if s["category"] in cats]

    commercial_units_max, commercial_share = 0.0, 0.0
    if personal:
        # ---- Personal-effects relief -----------------------------------------------------
        commercial = {c: s for c, s in comp.items() if c != PE}
        units = {c: scan["category_area_px"].get(c, 0) / CATEGORIES[c].unit_area_px for c in commercial}
        commercial_share = sum(commercial.values())
        commercial_units_max = max(units.values(), default=0.0)
        big = [c for c in commercial if units[c] >= COMMERCIAL_UNITS or commercial[c] >= COMMERCIAL_SHARE]
        if big:
            top = max(big, key=lambda c: units[c])
            mass = scan["category_mass_kg"].get(top, 0)
            duty = estimate_duty(top, mass)
            sev = "high" if units[top] >= 20 or commercial[top] >= 0.4 else "medium"
            flags.append(Flag(
                "COMMERCIAL_QUANTITY", sev, "ml", "Commercial quantity in personal effects",
                f"Declared as personal effects, but the scan shows about {units[top]:.0f} identical {_lab(top)} "
                f"packages (~{mass:,} kg) packed together among the household goods. Personal belongings are "
                f"varied; a block of identical packages points to goods for sale. Estimated duty at stake if "
                f"confirmed: about ${duty:,.0f}.",
                {"category": top, "estimated_packages": round(units[top]), "mass_kg": mass,
                 "share_of_cargo_mass": round(commercial[top], 3), "estimated_duty_usd": round(duty)},
                section_boxes(set(big))))
        elif decl.get("frequent_relief_claims") and units.get("electronics", 0) >= 1:
            n = units["electronics"]
            flags.append(Flag(
                "REPEAT_RELIEF_PATTERN", "medium", "rules+ml", "Same goods again under personal relief",
                f"The scan shows about {n:.0f} electronics carton{'s' if round(n) != 1 else ''} among the household goods. "
                f"For a single household move that is normal, but this importer has claimed personal-effects relief "
                f"{decl['relief_claims_12m']} times in 12 months. Repeated 'personal' electronics are a known way to "
                f"import goods for resale duty-free; identical-looking items are easy to pass off as one's own.",
                {"electronics_cartons_est": round(n), "claims_12m": decl["relief_claims_12m"]},
                section_boxes({"electronics"})))
        undeclared_share = commercial_share
        declared_seen = comp.get(PE, 0.0)
        dominant = max(comp, key=comp.get) if comp else None
    else:
        # ---- Commercial imports ------------------------------------------------------------
        undeclared = {c: s for c, s in comp.items() if c not in declared}
        undeclared_share = sum(undeclared.values())
        undeclared_area = sum(s for c, s in scan["composition_by_area"].items() if c not in declared)
        declared_seen = sum(s for c, s in comp.items() if c in declared)
        dominant = max(comp, key=comp.get) if comp else None
        goods_flag = None
        # Misdeclaration = the declared goods are essentially absent and something else dominates.
        # If the declared goods ARE clearly present alongside other goods, it is undeclared goods instead.
        if (declared and dominant and dominant not in declared and comp[dominant] >= DOMINANT_SHARE
                and declared_seen < DECLARED_PRESENT_SHARE):
            conf = max((s["confidence"] for s in sections if s["category"] == dominant), default=scan["goods_confidence"])
            mass = scan["category_mass_kg"].get(dominant, 0)
            goods_flag = Flag(
                "GOODS_MISMATCH", "high" if conf >= CONFIDENT else "medium", "ml", "Scan does not match declared goods",
                f"Declared as {', '.join(_lab(c) for c in declared)}, but {comp[dominant] * 100:.0f}% of the cargo mass "
                f"looks like {_lab(dominant)} (model confidence {conf:.2f}). The highlighted regions show the "
                f"packing pattern the model recognised.",
                {"declared": sorted(declared), "scan_dominant": dominant,
                 "scan_share_of_mass": round(comp[dominant], 3), "model_confidence": conf,
                 "scan_composition": comp, "estimated_duty_if_undeclared_usd": round(estimate_duty(dominant, mass))},
                section_boxes({dominant}))
        elif undeclared and (undeclared_share >= UNDECLARED_SHARE or undeclared_area >= UNDECLARED_AREA_SHARE):
            top = max(undeclared, key=lambda c: scan["composition_by_area"].get(c, 0))
            located = [s for s in sections if s["category"] in undeclared]
            where = _where(located[0]) if located else ""
            duty = sum(estimate_duty(c, scan["category_mass_kg"].get(c, 0)) for c in undeclared)
            goods_flag = Flag(
                "UNDECLARED_GOODS", "high" if max(undeclared_share, undeclared_area) >= 0.3 else "medium", "ml",
                "Undeclared goods in the load",
                f"About {undeclared_area * 100:.0f}% of the loaded area ({undeclared_share * 100:.0f}% of the cargo mass) "
                f"looks like goods that are not on the declaration (mainly {_lab(top)}).{where} "
                f"Estimated duty at stake: about ${duty:,.0f}.",
                {"declared": sorted(declared), "undeclared_share_of_mass": round(undeclared_share, 3),
                 "undeclared_share_of_area": round(undeclared_area, 3),
                 "undeclared": undeclared, "scan_composition": comp, "estimated_duty_usd": round(duty)},
                section_boxes(set(undeclared)))
        if goods_flag:
            flags.append(goods_flag)

        for c, share in decl["declared_category_share"].items():
            if share >= 0.3 and comp.get(c, 0.0) < DECLARED_MISSING_SHARE and comp:
                flags.append(Flag(
                    "DECLARED_GOODS_NOT_SEEN", "medium", "ml", "Declared goods not visible",
                    f"{CATEGORIES[c].label} make up {share * 100:.0f}% of the declared weight, but the scan shows "
                    f"almost none ({comp.get(c, 0.0) * 100:.0f}% of cargo mass).",
                    {"category": c, "declared_share": round(share, 3), "scan_share": round(comp.get(c, 0.0), 3)}))

    conc = scan["concealment"]
    if conc["regions"] and conc["regions"][0]["max_prob"] >= CONCEAL_MEDIUM:
        top = conc["regions"][0]
        sev = "high" if top["max_prob"] >= CONCEAL_HIGH else "medium"
        n = len(conc["regions"])
        flags.append(Flag(
            "CONCEALMENT_SUSPECTED", sev, "ml", "Possible concealment",
            f"{'A region' if n == 1 else f'{n} regions'} of about {top['area_m2']:.2f} m² "
            f"{'does' if n == 1 else 'do'} not fit the surrounding goods and resemble{'s' if n == 1 else ''} hidden "
            f"items or a built compartment (peak probability {top['max_prob']:.2f}). Estimated extra mass "
            f"about {top['mass_kg']:,} kg.",
            {"regions": conc["regions"], "max_prob": conc["max_prob"]},
            [r["bbox"] for r in conc["regions"]]))

    return {
        "flags": [f.to_dict() for f in sort_flags(flags)],
        "summary": {
            "undeclared_share": round(undeclared_share, 4),
            "declared_seen_share": round(declared_seen, 4),
            "dominant_scan_category": dominant,
            "dominant_is_declared": bool(dominant in declared) if dominant else True,
            "commercial_units_max": round(commercial_units_max, 1),
            "commercial_share": round(commercial_share, 4),
        },
    }
