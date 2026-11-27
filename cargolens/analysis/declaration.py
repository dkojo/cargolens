"""Declaration parser: turns the paperwork into expectations the scan can be checked against.

Uses only the declaration, the trader records and the catalog/tariff, which is what a real
targeting system would have. Rules here are deliberately simple and transparent.
"""

from __future__ import annotations

from ..catalog import CATEGORIES, MISCLASSIFICATION_PAIRS, description_to_hs, hs_line, hs_to_category, value_range
from .flags import Flag

VALUE_LOW_FACTOR = 0.85          # flag if declared value/kg < 85% of the line's typical lower bound
FREQUENT_RELIEF_CLAIMS = 3       # personal-effects relief claimed this many times in 12 months
# Reverse map: low-duty code -> the higher-duty codes that are commonly misclassified into it.
MISCLASSIFICATION_SOURCES: dict[str, list[str]] = {}
for _src, _dst in MISCLASSIFICATION_PAIRS.items():
    MISCLASSIFICATION_SOURCES.setdefault(_dst, []).append(_src)


def parse_declaration(declaration: dict, shipper: dict | None = None, consignee: dict | None = None) -> dict:
    items, flags = [], []
    category_weight: dict[str, float] = {}
    text_mismatch, misclass_target, max_duty_gap = False, False, 0.0
    for it in declaration["items"]:
        code = it["hs_code"]
        cat = hs_to_category(code)
        ln = hs_line(code)
        enriched = {**it, "category": cat}
        if cat is None or ln is None:
            flags.append(Flag(
                "HS_UNKNOWN", "medium", "rules", "Unrecognised HS code",
                f"Line {it['line']} declares HS {code}, which is not in the reference tariff, "
                f"so the scan cannot be checked against it.",
                {"line": it["line"], "hs_code": code}))
            items.append(enriched)
            continue
        category_weight[cat] = category_weight.get(cat, 0.0) + it["gross_weight_kg"]
        vpk = it["customs_value_usd"] / max(1.0, it["gross_weight_kg"])
        lo, hi = value_range(code)
        enriched.update(category_label=CATEGORIES[cat].label, value_per_kg=round(vpk, 2),
                        typical_value_per_kg=[lo, hi], value_ratio=round(vpk / lo, 3),
                        duty_pct=ln.duty_pct, declared_duty_usd=round(it["customs_value_usd"] * ln.duty_pct / 100, 2))

        # 1. Does the description describe the goods the code says? (catches honest-description misclassification)
        implied = description_to_hs(it["description"])
        if implied and implied[0] != code:
            true_ln = hs_line(implied[0])
            gap = true_ln.duty_pct - ln.duty_pct
            text_mismatch = True
            max_duty_gap = max(max_duty_gap, gap)
            sev = "high" if gap >= 10 else "medium"
            flags.append(Flag(
                "HS_DESCRIPTION_MISMATCH", sev, "rules", "Description does not match HS code",
                f"Line {it['line']} describes '{it['description']}', which is classified under HS {true_ln.code} "
                f"({true_ln.duty_pct:g}% duty), but it was entered under HS {code} '{ln.description}' "
                f"({ln.duty_pct:g}%). If the description is right, about ${it['customs_value_usd'] * max(gap, 0) / 100:,.0f} "
                f"of duty is at stake.",
                {"line": it["line"], "declared_code": code, "implied_code": true_ln.code,
                 "declared_duty_pct": ln.duty_pct, "implied_duty_pct": true_ln.duty_pct,
                 "duty_at_stake_usd": round(it["customs_value_usd"] * max(gap, 0) / 100, 2)}))

        # 2. Is the code a known low-duty target for misclassification? (guidance, not an accusation)
        if code in MISCLASSIFICATION_SOURCES:
            misclass_target = True
            src = [hs_line(c) for c in MISCLASSIFICATION_SOURCES[code]]
            gap = max(s.duty_pct for s in src) - ln.duty_pct
            max_duty_gap = max(max_duty_gap, gap)
            flags.append(Flag(
                "MISCLASSIFICATION_TARGET", "info", "rules", "Code often used to misclassify goods",
                f"HS {code} '{ln.description}' ({ln.duty_pct:g}%) is a common target for entering "
                f"{' / '.join(s.description.lower() for s in src)} ({', '.join(f'{s.duty_pct:g}%' for s in src)}). "
                f"Worth confirming the goods are what the code says.",
                {"line": it["line"], "declared_code": code, "often_confused_with": [s.code for s in src],
                 "duty_gap_pct": gap}))

        if vpk < lo * VALUE_LOW_FACTOR:
            flags.append(Flag(
                "VALUE_LOW", "medium", "rules", "Declared value unusually low",
                f"Line {it['line']} ({it['description']}) is declared at ${vpk:,.2f}/kg. "
                f"Goods under this code are typically ${lo:,.2f}-${hi:,.2f}/kg, which suggests possible undervaluation.",
                {"line": it["line"], "declared_value_per_kg": round(vpk, 2), "typical_range": [lo, hi]}))
        items.append(enriched)

    declared_cats = list(category_weight)
    total_w = sum(category_weight.values()) or 1.0
    regime = declaration.get("regime", "commercial_import")
    unusual = False
    if shipper and declared_cats:
        outside = [c for c in declared_cats if c not in shipper.get("specialties", [])]
        if outside:
            unusual = True
            flags.append(Flag(
                "UNUSUAL_FOR_SHIPPER", "info", "rules", "Unusual goods for this shipper",
                f"{shipper['name']} normally ships {', '.join(CATEGORIES[s].label.lower() for s in shipper['specialties'])}; "
                f"this declaration is for {', '.join(CATEGORIES[c].label.lower() for c in outside)}.",
                {"shipper_specialties": shipper["specialties"], "declared": outside}))

    # 3. Repeated personal-effects relief: each shipment can look innocent; the pattern cannot.
    claims = int((consignee or {}).get("personal_declarations_12m", 0))
    frequent = regime == "personal_effects_relief" and claims >= FREQUENT_RELIEF_CLAIMS
    if frequent:
        flags.append(Flag(
            "FREQUENT_RELIEF_CLAIMS", "medium" if claims >= 5 else "low", "rules", "Repeated personal-effects claims",
            f"This importer has claimed personal-effects relief {claims} times in the last 12 months. The relief is "
            f"normally used once, when a resident moves home. Repeated claims are a known way to bring in small "
            f"quantities of identical goods duty-free, one 'personal' item at a time.",
            {"claims_12m": claims, "threshold": FREQUENT_RELIEF_CLAIMS}))

    return {
        "items": items,
        "regime": regime,
        "declared_categories": declared_cats,
        "declared_category_share": {c: w / total_w for c, w in category_weight.items()},
        "declared_weight_kg": float(declaration["total_gross_weight_kg"]),
        "declared_packages": int(declaration["total_packages"]),
        "declared_value_usd": float(declaration.get("total_customs_value_usd",
                                                    sum(i["customs_value_usd"] for i in declaration["items"]))),
        "min_value_ratio": min((i.get("value_ratio", 9.9) for i in items), default=9.9),
        "unusual_for_shipper": unusual,
        "hs_text_mismatch": text_mismatch,
        "misclassification_target": misclass_target,
        "max_duty_gap_pct": max_duty_gap,
        "relief_claims_12m": claims,
        "frequent_relief_claims": frequent,
        "flags": flags,
    }
