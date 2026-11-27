"""Mismatch engine: compares what the scan shows with what was declared, and explains every gap.

Inputs come from three independent sources, kept separate so the officer can see each one:
  - declaration parser (rules)  -> what was claimed
  - physics weight check         -> how heavy the load really is
  - scan model summary (ML)      -> what goods appear where, and possible concealments

Thresholds are named constants. They were chosen on the VALIDATION split, never on the test split.
"""

from __future__ import annotations

from ..catalog import CATEGORIES
from ..synth import physics as ph
from .flags import Flag, sort_flags

DOMINANT_SHARE = 0.50          # undeclared goods making up >= 50% of scanned cargo mass -> misdeclaration
UNDECLARED_SHARE = 0.15        # undeclared goods >= 15% of cargo mass -> undeclared items
DECLARED_MISSING_SHARE = 0.05  # a declared line (>=30% of declared weight) seen in < 5% of cargo
DECLARED_PRESENT_SHARE = 0.20  # declared goods >= 20% of cargo mass count as "present"
CONFIDENT = 0.5                # below this model confidence a goods flag is downgraded to medium
CONCEAL_MEDIUM, CONCEAL_HIGH = 0.5, 0.8


def _lab(cat: str) -> str:
    return CATEGORIES[cat].label.lower()


def compare(decl: dict, weight: dict, scan: dict) -> dict:
    flags: list[Flag] = list(decl["flags"]) + list(weight["flags"])
    declared = set(decl["declared_categories"])
    comp = scan["composition_by_mass"]
    undeclared = {c: s for c, s in comp.items() if c not in declared}
    undeclared_share = sum(undeclared.values())
    declared_seen = sum(s for c, s in comp.items() if c in declared)
    dominant = max(comp, key=comp.get) if comp else None
    sections = scan["sections"]

    def section_boxes(cats: set[str]) -> list[list[int]]:
        return [[ph.INT_TOP, ph.INT_BOTTOM, s["x0"], s["x1"]] for s in sections if s["category"] in cats]

    goods_flag = None
    # Misdeclaration = the declared goods are essentially absent and something else dominates.
    # If the declared goods ARE clearly present alongside other goods, it is undeclared goods instead.
    if (declared and dominant and dominant not in declared and comp[dominant] >= DOMINANT_SHARE
            and declared_seen < DECLARED_PRESENT_SHARE):
        conf = max((s["confidence"] for s in sections if s["category"] == dominant), default=scan["goods_confidence"])
        goods_flag = Flag(
            "GOODS_MISMATCH", "high" if conf >= CONFIDENT else "medium", "ml", "Scan does not match declared goods",
            f"Declared as {', '.join(_lab(c) for c in declared)}, but {comp[dominant] * 100:.0f}% of the cargo mass "
            f"looks like {_lab(dominant)} (model confidence {conf:.2f}). The highlighted regions show the "
            f"packing pattern the model recognised.",
            {"declared": sorted(declared), "scan_dominant": dominant,
             "scan_share_of_mass": round(comp[dominant], 3), "model_confidence": conf,
             "scan_composition": comp},
            section_boxes({dominant}))
    elif undeclared_share >= UNDECLARED_SHARE:
        top = max(undeclared, key=undeclared.get)
        located = [s for s in sections if s["category"] in undeclared]
        where = ""
        if located:
            s0 = located[0]
            pos =(s0["x0"] - ph.INT_LEFT) * ph.PX_W_CM / 100
            if pos < 0.5:
                where = " It is loaded at the nose (front wall) of the container, behind the declared goods."
            elif pos < 3:
                where = f" It starts {pos:.1f} m from the nose of the container, behind the declared goods."
            else:
                where = f" It starts {pos:.1f} m from the nose of the container."
        goods_flag = Flag(
            "UNDECLARED_GOODS", "high" if undeclared_share >= 0.3 else "medium", "ml", "Undeclared goods in the load",
            f"About {undeclared_share * 100:.0f}% of the cargo mass looks like goods that are not on the declaration "
            f"(mainly {_lab(top)}).{where}",
            {"declared": sorted(declared), "undeclared_share_of_mass": round(undeclared_share, 3),
             "undeclared": undeclared, "scan_composition": comp},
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
        },
    }
