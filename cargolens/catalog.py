"""Goods catalog and (fictional) tariff: the domain reference shared by the generator and the analysis.

This plays the role a customs tariff / commodity reference plays in real targeting work:
for each broad goods category it records which HS lines belong to it, their duty rates,
typical values, and the keywords their commercial descriptions use.

Nothing here is secret ground truth. A real system would build the same table from the
national tariff and from historical clean inspections, so the analysis may legitimately use it.

Duty rates are FICTIONAL (the tariff of the fictional Port Meridian). They are set so the
classic misclassification pairs carry a realistic incentive (DECISIONS D-017).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HSLine:
    code: str                    # HS subheading (6 digits, dotted for readability)
    description: str             # commercial description as it would appear on a declaration
    package_type: str            # what one declared "package" is (bale, carton, drum, ...)
    duty_pct: float              # ad valorem duty (fictional tariff)
    keywords: tuple[str, ...]    # words that identify this line in free-text descriptions
    primary: bool = True         # False = a legitimate but less common line, often the TARGET of misclassification
    value_usd_per_kg: tuple[float, float] | None = None   # overrides the category range if set


@dataclass(frozen=True)
class GoodsCategory:
    key: str
    label: str
    hs_lines: tuple[HSLine, ...]
    value_usd_per_kg: tuple[float, float]  # typical declared customs value range
    color: str                             # UI colour: validated categorical slot (DECISIONS D-019)
    unit_area_px: int                      # typical scan footprint of one package (to estimate counts)

    def line(self, code: str) -> HSLine | None:
        return next((ln for ln in self.hs_lines if ln.code == code), None)

    @property
    def primary_lines(self) -> tuple[HSLine, ...]:
        return tuple(ln for ln in self.hs_lines if ln.primary)


CATEGORIES: dict[str, GoodsCategory] = {
    c.key: c
    for c in [
        GoodsCategory(
            "textiles", "Textiles & apparel",
            (
                HSLine("6109.10", "Cotton T-shirts, knitted", "bale", 25.0, ("t-shirt", "knitted")),
                HSLine("6203.42", "Men's cotton trousers", "bale", 25.0, ("trousers",)),
                HSLine("5208.12", "Woven cotton fabric, unbleached", "bale", 10.0, ("fabric", "woven")),
                HSLine("6309.00", "Worn clothing and used textile articles", "bale", 5.0, ("worn", "used"),
                       primary=False, value_usd_per_kg=(0.8, 2.5)),
            ),
            (6.0, 15.0), "#e87ba4", 900,
        ),
        GoodsCategory(
            "electronics", "Consumer electronics",
            (
                HSLine("8517.13", "Smartphones", "carton", 15.0, ("smartphone",)),
                HSLine("8471.30", "Portable laptop computers", "carton", 5.0, ("laptop", "notebook computer")),
                HSLine("8528.72", "LCD television receivers", "carton", 20.0, ("television",)),
                HSLine("8517.79", "Parts of telephone sets", "carton", 2.0, ("parts of telephone",), primary=False),
                HSLine("8528.52", "Computer monitors (no tuner)", "carton", 0.0, ("monitor",), primary=False),
            ),
            (25.0, 80.0), "#2a78d6", 400,
        ),
        GoodsCategory(
            "machinery", "Industrial machinery & parts",
            (
                HSLine("8413.70", "Centrifugal pumps", "crate", 10.0, ("pump",)),
                HSLine("8483.40", "Gearboxes and speed changers", "crate", 10.0, ("gearbox",)),
                HSLine("8467.29", "Electromechanical hand tools", "crate", 12.0, ("hand tool",)),
                HSLine("8413.91", "Parts of pumps", "crate", 2.0, ("parts of pump",), primary=False),
            ),
            (8.0, 20.0), "#6250d6", 4000,
        ),
        GoodsCategory(
            "liquids", "Bulk liquids in drums / IBCs",
            (
                HSLine("1511.90", "Refined palm oil", "drum", 15.0, ("palm oil",)),
                HSLine("3824.99", "Chemical preparations, n.e.s.", "drum", 5.0, ("chemical",)),
                HSLine("2710.19", "Lubricating oils", "drum", 10.0, ("lubricating",)),
            ),
            (1.0, 4.0), "#eda100", 800,
        ),
        GoodsCategory(
            "foodstuffs", "Bagged foodstuffs",
            (
                HSLine("1006.30", "Milled rice, 50 kg bags", "bag", 20.0, ("rice",)),
                HSLine("1701.99", "Refined cane sugar, 50 kg bags", "bag", 35.0, ("refined", "sugar")),
                HSLine("1101.00", "Wheat flour, 25 kg bags", "bag", 15.0, ("flour",)),
                HSLine("1701.14", "Raw cane sugar, 50 kg bags", "bag", 10.0, ("raw cane sugar",), primary=False),
            ),
            (0.6, 2.0), "#1baf7a", 300,
        ),
        GoodsCategory(
            "furniture", "Furniture",
            (
                HSLine("9401.61", "Upholstered seats with wooden frames", "piece", 20.0, ("upholstered", "seat")),
                HSLine("9403.60", "Wooden furniture, n.e.s.", "piece", 20.0, ("wooden furniture",)),
                HSLine("9403.20", "Metal furniture", "piece", 20.0, ("metal furniture",)),
                HSLine("9401.90", "Parts of seats", "piece", 5.0, ("parts of seats",), primary=False),
            ),
            (3.0, 8.0), "#008300", 2500,
        ),
        GoodsCategory(
            "ceramics", "Ceramic tiles",
            (
                HSLine("6907.21", "Glazed ceramic floor tiles", "pallet", 30.0, ("floor tiles",)),
                HSLine("6907.22", "Ceramic wall tiles", "pallet", 30.0, ("wall tiles",)),
                HSLine("6914.90", "Other ceramic articles, n.e.s.", "pallet", 10.0, ("ceramic articles",), primary=False),
            ),
            (0.5, 1.5), "#e34948", 2000,
        ),
        GoodsCategory(
            "tobacco", "Cigarettes & tobacco",
            (
                HSLine("2402.20", "Cigarettes containing tobacco", "master case", 150.0, ("cigarette",)),
                HSLine("2403.19", "Smoking tobacco", "master case", 100.0, ("smoking tobacco",)),
                HSLine("2401.10", "Unmanufactured tobacco, not stemmed", "bale", 10.0, ("unmanufactured",),
                       primary=False, value_usd_per_kg=(3.0, 8.0)),
            ),
            (30.0, 60.0), "#eb6834", 380,
        ),
        GoodsCategory(
            "personal_effects", "Personal effects & household goods",
            (
                # Chapter 98 headings are reserved for national use; this is the fictional tariff's relief heading.
                HSLine("9803.00", "Personal and household effects of a returning resident", "carton", 0.0,
                       ("personal", "household effects")),
            ),
            (2.0, 10.0), "#8f8d86", 600,
        ),
    ]
}

CATEGORY_KEYS: tuple[str, ...] = tuple(CATEGORIES)

# How often each category is declared overall (shippers still specialise; see synth.context).
CATEGORY_PRIOR: dict[str, float] = {
    "textiles": 0.17, "electronics": 0.15, "machinery": 0.13, "liquids": 0.09,
    "foodstuffs": 0.13, "furniture": 0.09, "ceramics": 0.08, "tobacco": 0.08, "personal_effects": 0.08,
}

# (Commercial goods hidden in PERSONAL EFFECTS are modelled separately, as their own irregularity
# type, because they need a private importer as consignee.)
# Misdeclaration is usually economically motivated: high-duty or restricted goods are declared
# as cheap, low-duty goods that load similarly. Keys are the ACTUAL goods, values the
# categories smugglers tend to DECLARE instead (with relative weights).
MISDECLARATION_COVER: dict[str, dict[str, float]] = {
    "electronics": {"furniture": 0.4, "textiles": 0.3, "machinery": 0.3},
    "tobacco": {"foodstuffs": 0.4, "textiles": 0.35, "furniture": 0.25},
    "textiles": {"furniture": 0.6, "foodstuffs": 0.4},
    "machinery": {"ceramics": 0.5, "furniture": 0.5},
    "liquids": {"foodstuffs": 0.6, "ceramics": 0.4},
    "foodstuffs": {"ceramics": 1.0},
    "furniture": {"textiles": 1.0},
    "ceramics": {"foodstuffs": 1.0},
    "personal_effects": {"furniture": 1.0},
}

# HS misclassification: the goods are what they appear to be, but they are entered under a
# lower-duty code. Each pair is a well-known pattern: TVs as monitors, complete phones as
# parts, new clothing as worn clothing, cigarettes as raw tobacco, refined sugar as raw sugar.
MISCLASSIFICATION_PAIRS: dict[str, str] = {
    "8528.72": "8528.52",
    "8517.13": "8517.79",
    "6109.10": "6309.00",
    "6203.42": "6309.00",
    "2402.20": "2401.10",
    "1701.99": "1701.14",
    "8413.70": "8413.91",
    "9401.61": "9401.90",
    "6907.21": "6914.90",
}

_LINES: dict[str, tuple[str, HSLine]] = {ln.code: (c.key, ln) for c in CATEGORIES.values() for ln in c.hs_lines}


def hs_line(code: str) -> HSLine | None:
    hit = _LINES.get(code)
    return hit[1] if hit else None


def hs_to_category(hs_code: str) -> str | None:
    """Map a declared HS code to a catalog category (exact subheading, then 4-digit heading)."""
    if hs_code in _LINES:
        return _LINES[hs_code][0]
    heading = hs_code[:4]
    for code, (cat, _) in _LINES.items():
        if code[:4] == heading:
            return cat
    return None


def description_to_hs(description: str) -> list[str]:
    """HS lines whose keywords appear in a free-text description (most specific match first).

    Used to check that the description and the code tell the same story. The keyword list is
    a stand-in for the tariff's explanatory notes; a production system would use a trained text
    classifier here.
    """
    text = description.lower()
    hits = []
    for code, (_, ln) in _LINES.items():
        score = max((len(k) for k in ln.keywords if k in text), default=0)
        if score:
            hits.append((score, code))
    return [code for _, code in sorted(hits, reverse=True)]


def value_range(code: str) -> tuple[float, float]:
    cat, ln = _LINES[code]
    return ln.value_usd_per_kg or CATEGORIES[cat].value_usd_per_kg
