"""Goods catalog: the domain reference shared by the data generator and (later) the declaration parser.

This plays the role a customs tariff / commodity reference plays in real targeting work:
for each broad goods category it records which HS codes belong to it, how the goods are
typically packed, what they typically weigh per unit of scanned area, and what they are
typically worth per kilogram.

Nothing here is secret ground truth. A real system would build the same table from tariff
data and historical clean inspections, so the matcher may legitimately use it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HSLine:
    code: str          # HS subheading (6 digits, dotted for readability)
    description: str   # commercial description as it would appear on a declaration
    package_type: str  # how one declared "package" looks (bale, carton, drum, ...)


@dataclass(frozen=True)
class GoodsCategory:
    key: str
    label: str
    hs_lines: tuple[HSLine, ...]
    value_usd_per_kg: tuple[float, float]  # typical declared customs value range
    duty_band: str                         # rough tariff exposure: drives which swaps are "profitable"
    color: str                             # UI colour for this category (hex)


CATEGORIES: dict[str, GoodsCategory] = {
    c.key: c
    for c in [
        GoodsCategory(
            "textiles", "Textiles & apparel",
            (
                HSLine("6109.10", "Cotton T-shirts, knitted", "bale"),
                HSLine("6203.42", "Men's cotton trousers", "bale"),
                HSLine("5208.12", "Woven cotton fabric, unbleached", "bale"),
            ),
            (6.0, 15.0), "medium", "#8B5CF6",
        ),
        GoodsCategory(
            "electronics", "Consumer electronics",
            (
                HSLine("8517.13", "Smartphones", "carton"),
                HSLine("8471.30", "Portable laptop computers", "carton"),
                HSLine("8528.72", "LCD television receivers", "carton"),
            ),
            (25.0, 80.0), "high", "#06B6D4",
        ),
        GoodsCategory(
            "machinery", "Industrial machinery & parts",
            (
                HSLine("8413.70", "Centrifugal pumps", "crate"),
                HSLine("8483.40", "Gearboxes and speed changers", "crate"),
                HSLine("8467.29", "Electromechanical hand tools", "crate"),
            ),
            (8.0, 20.0), "low", "#64748B",
        ),
        GoodsCategory(
            "liquids", "Bulk liquids in drums / IBCs",
            (
                HSLine("1511.90", "Refined palm oil", "drum"),
                HSLine("3824.99", "Chemical preparations, n.e.s.", "drum"),
                HSLine("2710.19", "Lubricating oils", "drum"),
            ),
            (1.0, 4.0), "medium", "#F59E0B",
        ),
        GoodsCategory(
            "foodstuffs", "Bagged foodstuffs",
            (
                HSLine("1006.30", "Milled rice, 50 kg bags", "bag"),
                HSLine("1701.99", "Refined cane sugar, 50 kg bags", "bag"),
                HSLine("1101.00", "Wheat flour, 25 kg bags", "bag"),
            ),
            (0.6, 2.0), "low", "#22C55E",
        ),
        GoodsCategory(
            "furniture", "Furniture",
            (
                HSLine("9401.61", "Upholstered seats with wooden frames", "piece"),
                HSLine("9403.60", "Wooden furniture, n.e.s.", "piece"),
                HSLine("9403.20", "Metal furniture", "piece"),
            ),
            (3.0, 8.0), "low", "#A16207",
        ),
        GoodsCategory(
            "ceramics", "Ceramic tiles",
            (
                HSLine("6907.21", "Glazed ceramic floor tiles", "pallet"),
                HSLine("6907.22", "Ceramic wall tiles", "pallet"),
            ),
            (0.5, 1.5), "low", "#EF4444",
        ),
        GoodsCategory(
            "tobacco", "Cigarettes & tobacco",
            (
                HSLine("2402.20", "Cigarettes containing tobacco", "master case"),
                HSLine("2403.19", "Smoking tobacco", "master case"),
            ),
            (30.0, 60.0), "very high", "#EC4899",
        ),
    ]
}

CATEGORY_KEYS: tuple[str, ...] = tuple(CATEGORIES)

# How often each category is declared overall (shippers still specialise; see synth.context).
CATEGORY_PRIOR: dict[str, float] = {
    "textiles": 0.18, "electronics": 0.16, "machinery": 0.14, "liquids": 0.10,
    "foodstuffs": 0.14, "furniture": 0.10, "ceramics": 0.08, "tobacco": 0.10,
}

# Misdeclaration is usually economically motivated: high-duty or restricted goods are
# declared as cheap, low-duty goods that load similarly. Keys are the ACTUAL goods,
# values the categories smugglers tend to DECLARE instead (with relative weights).
MISDECLARATION_COVER: dict[str, dict[str, float]] = {
    "electronics": {"furniture": 0.4, "textiles": 0.3, "machinery": 0.3},
    "tobacco": {"foodstuffs": 0.4, "textiles": 0.35, "furniture": 0.25},
    "textiles": {"furniture": 0.6, "foodstuffs": 0.4},
    "machinery": {"ceramics": 0.5, "furniture": 0.5},
    "liquids": {"foodstuffs": 0.6, "ceramics": 0.4},
    "foodstuffs": {"ceramics": 1.0},
    "furniture": {"textiles": 1.0},
    "ceramics": {"foodstuffs": 1.0},
}


def hs_to_category(hs_code: str) -> str | None:
    """Map a declared HS code to a catalog category (exact subheading, then 4-digit heading)."""
    for cat in CATEGORIES.values():
        if any(line.code == hs_code for line in cat.hs_lines):
            return cat.key
    heading = hs_code[:4]
    for cat in CATEGORIES.values():
        if any(line.code[:4] == heading for line in cat.hs_lines):
            return cat.key
    return None
