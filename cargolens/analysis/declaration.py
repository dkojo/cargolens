"""Declaration parser: turns the paperwork into expectations the scan can be checked against.

Uses only the declaration, the trader record and the goods catalog (a tariff-style reference),
which is what a real targeting system would have.
"""

from __future__ import annotations

from ..catalog import CATEGORIES, hs_to_category
from .flags import Flag

VALUE_LOW_FACTOR = 0.85     # flag if declared value/kg < 85% of the catalog's lower bound


def parse_declaration(declaration: dict, shipper: dict | None = None) -> dict:
    items, flags = [], []
    category_weight: dict[str, float] = {}
    for it in declaration["items"]:
        cat = hs_to_category(it["hs_code"])
        enriched = {**it, "category": cat}
        if cat is None:
            flags.append(Flag(
                "HS_UNKNOWN", "medium", "rules", "Unrecognised HS code",
                f"Line {it['line']} declares HS {it['hs_code']}, which is not in the reference catalog, "
                f"so the scan cannot be checked against it.",
                {"line": it["line"], "hs_code": it["hs_code"]}))
            items.append(enriched)
            continue
        c = CATEGORIES[cat]
        category_weight[cat] = category_weight.get(cat, 0.0) + it["gross_weight_kg"]
        vpk = it["customs_value_usd"] / max(1.0, it["gross_weight_kg"])
        lo, hi = c.value_usd_per_kg
        enriched.update(category_label=c.label, value_per_kg=round(vpk, 2),
                        typical_value_per_kg=[lo, hi], value_ratio=round(vpk / lo, 3))
        if vpk < lo * VALUE_LOW_FACTOR:
            flags.append(Flag(
                "VALUE_LOW", "medium", "rules", "Declared value unusually low",
                f"Line {it['line']} ({it['description']}) is declared at ${vpk:,.2f}/kg. "
                f"Goods of this type are typically ${lo:,.2f}-${hi:,.2f}/kg, which suggests possible undervaluation.",
                {"line": it["line"], "declared_value_per_kg": round(vpk, 2), "typical_range": [lo, hi]}))
        items.append(enriched)

    declared_cats = list(category_weight)
    total_w = sum(category_weight.values()) or 1.0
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

    return {
        "items": items,
        "declared_categories": declared_cats,
        "declared_category_share": {c: w / total_w for c, w in category_weight.items()},
        "declared_weight_kg": float(declaration["total_gross_weight_kg"]),
        "declared_packages": int(declaration["total_packages"]),
        "min_value_ratio": min((i.get("value_ratio", 9.9) for i in items), default=9.9),
        "unusual_for_shipper": unusual,
        "flags": flags,
    }
