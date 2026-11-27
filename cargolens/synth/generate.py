"""Generate the synthetic CargoLens dataset.

Usage:
    python -m cargolens.synth.generate --n 4000 --out data/synthetic/v2

Output layout (everything is reproducible from the seed; nothing here is real data):
    images/<id>.png      16-bit transmission scan (bright = little material, dark = dense)
    masks/<id>.png       8-bit label map: 0 air, 1 container, 10+k goods category k, 200 concealment
    shipments.jsonl      one record per shipment: scan paths, declaration, trader context, ground truth
    manifest.json        configuration, counts and version, so every figure can be traced to its data
    preview.png          contact sheet for human review

Ground truth is kept in a separate `ground_truth` block of each record. Models and the UI may
only read `declaration`, `shipper`, `consignee` and the scan. The evaluation code reads the
ground truth.

v2 (27 Nov 2026), from the project owner's field experience (DECISIONS D-016):
  * personal effects / household goods (duty relief) as a category, with private importers
  * irregularity: commercial goods hidden in personal effects (large blocks, and small repeated
    quantities by importers who claim the relief again and again)
  * irregularity: HS misclassification into a lower-duty code (with or without a matching description)
  * every shipment records true and declared duty, so revenue at stake is known for the economics
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

from .. import __version__
from ..catalog import (CATEGORIES, CATEGORY_KEYS, CATEGORY_PRIOR, MISCLASSIFICATION_PAIRS,
                       MISDECLARATION_COVER, hs_line, value_range)
from . import physics as ph
from .anomalies import CONCEALMENT_KINDS, add_dense_block, add_false_wall, add_organic_packets
from .context import (COUNTRIES, PORT_OF_DISCHARGE, Trader, calibrate_intercept, make_individuals,
                      make_route, make_traders, risk_logit)
from .textures import RENDERERS

LABEL_AIR, LABEL_STRUCTURE, LABEL_CONCEALMENT = 0, 1, 200
CATEGORY_LABEL = {c: 10 + i for i, c in enumerate(CATEGORY_KEYS)}
PE = "personal_effects"
PE_LINE = "9803.00"

MISMATCH_TYPES = ("misdeclared_goods", "underdeclared_weight", "concealment", "undeclared_items",
                  "hs_misclassification", "commercial_in_personal_effects")


@dataclass
class SynthConfig:
    n_shipments: int = 4000
    seed: int = 20261127
    # Irregularities are deliberately over-represented (real-world rates are often ~1-3%),
    # so the models see enough positive examples. Evaluation re-weights to realistic
    # prevalence when computing cost-effectiveness figures (see docs/DECISIONS.md, D-006).
    mismatch_rate: float = 0.20
    # Mix for COMMERCIAL declarations.
    mismatch_mix: dict[str, float] = field(default_factory=lambda: {
        "misdeclared_goods": 0.20, "underdeclared_weight": 0.18, "concealment": 0.24,
        "undeclared_items": 0.14, "hs_misclassification": 0.24,
    })
    # Mix for PERSONAL-EFFECTS declarations.
    pe_mismatch_mix: dict[str, float] = field(default_factory=lambda: {
        "commercial_in_personal_effects": 0.70, "concealment": 0.20, "underdeclared_weight": 0.10,
    })
    mixed_load_rate: float = 0.15          # honest consolidated loads with two declared goods lines
    secondary_line_rate: float = 0.06      # honest use of less common lines (genuine monitors, worn clothing...)
    personal_laptop_rate: float = 0.35     # honest household moves that include a few electronics cartons
    n_shippers: int = 400
    n_consignees: int = 300
    n_individuals: int = 260
    start_date: str = "2026-09-01"
    days: int = 91
    split: tuple[float, float, float] = (0.70, 0.15, 0.15)   # chronological train / val / test
    # Difficulty knobs (defaults = standard v2; see stress_config() for the stress test).
    difficulty: str = "standard"
    noise_scale: float = 1.0               # detector noise multiplier (older / poorly maintained scanner)
    drift_sd: float = 0.04                 # scan-to-scan calibration drift
    conceal_strength: float = 1.0          # density of concealed items (lower = closer to the host goods)
    conceal_size: float = 1.0              # size of concealed items
    underdeclare_range: tuple[float, float] = (0.55, 0.85)
    front_loading_rate: float = 0.0        # misdeclared loads with genuine declared goods placed at the doors
    hs_honest_rate: float = 0.45           # misclassifications that keep the honest description (rest altered to match the code)
    pe_small_rate: float = 0.40            # personal-effects abuse in small, innocent-looking quantities


def stress_config(n_shipments: int = 1500, seed: int = 777) -> SynthConfig:
    """The stress test ("hard mode", Phase 5): the same world, but fraud is subtler, scans are noisier.

    Models trained on standard v2 data are evaluated on this set WITHOUT retraining. That mimics a
    deployed system meeting messier real-world data, and bounds how far the headline results can fall.
    """
    return SynthConfig(
        n_shipments=n_shipments, seed=seed, difficulty="stress", split=(0.0, 0.0, 1.0),
        noise_scale=2.0, drift_sd=0.08, conceal_strength=0.55, conceal_size=0.7,
        underdeclare_range=(0.80, 0.93), front_loading_rate=0.6, hs_honest_rate=0.15,
        pe_small_rate=0.65, mixed_load_rate=0.35,
    )


# ---------------------------------------------------------------------------------------
# Container identity
# ---------------------------------------------------------------------------------------
_OWNER_CODES = ["CLXU", "MRDU", "VLDU", "KSTU", "ZPHU", "ORVU", "TLMU", "BRNU"]   # fictional


def iso6346_check_digit(code10: str) -> int:
    """ISO 6346 check digit for a 4-letter + 6-digit container code (letter values skip multiples of 11)."""
    values, v = {}, 10
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if v % 11 == 0:
            v += 1
        values[ch] = v
        v += 1
    total = sum((values[c] if c.isalpha() else int(c)) * (2 ** i) for i, c in enumerate(code10))
    return total % 11 % 10


def container_id(rng: np.random.Generator) -> str:
    base = f"{rng.choice(_OWNER_CODES)}{int(rng.integers(0, 1_000_000)):06d}"
    return f"{base}{iso6346_check_digit(base)}"


# ---------------------------------------------------------------------------------------
# Scan rendering
# ---------------------------------------------------------------------------------------
def render_scan(rng: np.random.Generator, sections: list[dict], concealment: str | None,
                cfg: "SynthConfig | None" = None) -> dict:
    """Render a full scan.

    `sections` is an ordered list from the nose (front wall, left of the image) to the doors
    (right). Each section has a "category" and either a "fixed_px" length or a relative "share"
    of the remaining loaded length. The function fills in pixel extents, package counts and
    true masses.
    """
    interior = np.zeros((ph.INT_H, ph.INT_W), np.float32)     # true areal density (defines true mass)
    material = np.ones((ph.INT_H, ph.INT_W), np.float32)      # per-pixel attenuation factor of the material there
    labels = np.zeros((ph.INT_H, ph.INT_W), np.uint8)

    wall_w = int(rng.integers(8, 18)) if concealment == "false_wall" else 0
    start = wall_w + (1 if wall_w else 0)
    usable = int((ph.INT_W - start) * rng.uniform(0.60, 0.97))
    fixed = sum(s.get("fixed_px", 0) for s in sections)
    flexible = max(60, usable - fixed)
    share_total = sum(s.get("share", 1.0) for s in sections if "fixed_px" not in s) or 1.0

    x = start
    for sec in sections:
        length = sec["fixed_px"] if "fixed_px" in sec else max(30, int(flexible * sec.get("share", 1.0) / share_total))
        length = min(length, ph.INT_W - x)
        if length < 20:
            sec.update(x0=x + ph.INT_LEFT, x1=x + ph.INT_LEFT, packages=0, mass_kg=0.0)
            continue
        d_sec, units = RENDERERS[sec["category"]](rng, ph.INT_H, length)
        interior[:, x:x + length] += d_sec
        labels[:, x:x + length][d_sec > 1.0] = CATEGORY_LABEL[sec["category"]]
        material[:, x:x + length][d_sec > 1.0] = ph.MATERIAL_MU_FACTOR[sec["category"]]
        sec.update(x0=x + ph.INT_LEFT, x1=x + length + ph.INT_LEFT, packages=int(units),
                   mass_kg=float(d_sec.sum() * ph.PIXEL_AREA_CM2 / 1000.0))
        x += length + int(rng.integers(0, 4))
    cargo_end = min(x, ph.INT_W)

    total = sum(s["mass_kg"] for s in sections)
    if total > ph.MAX_PAYLOAD_KG:                 # respect the container's payload limit
        scale = ph.MAX_PAYLOAD_KG * rng.uniform(0.90, 0.99) / total
        interior *= scale
        for s in sections:
            s["mass_kg"] *= scale

    cfg = cfg or SynthConfig()
    bbox_int, anomaly_mass = None, 0.0
    if concealment:
        before = interior.copy()
        if concealment == "dense_block":
            bbox_int = add_dense_block(rng, interior, cargo_end, cfg.conceal_strength, cfg.conceal_size)
        elif concealment == "organic_packets":
            bbox_int = add_organic_packets(rng, interior, cargo_end, cfg.conceal_strength, cfg.conceal_size)
        else:
            bbox_int = add_false_wall(rng, interior, wall_w, cfg.conceal_strength)
        added = interior - before
        labels[added > 1.0] = LABEL_CONCEALMENT
        anomaly_mass = float(added.sum() * ph.PIXEL_AREA_CM2 / 1000.0)

    full = ph.structure_map()
    full[ph.INT_TOP:ph.INT_BOTTOM, ph.INT_LEFT:ph.INT_RIGHT] += interior * material
    mu_scale = float(rng.normal(1.0, cfg.drift_sd))
    t = ph.to_transmission(full, rng, mu_scale, cfg.noise_scale)

    mask = np.zeros((ph.IMG_H, ph.IMG_W), np.uint8)
    mask[ph.structure_map() > 1.0] = LABEL_STRUCTURE
    mask[ph.INT_TOP:ph.INT_BOTTOM, ph.INT_LEFT:ph.INT_RIGHT] = np.where(
        labels > 0, labels, mask[ph.INT_TOP:ph.INT_BOTTOM, ph.INT_LEFT:ph.INT_RIGHT])

    bbox = None
    if bbox_int:
        y0, y1, x0, x1 = bbox_int
        bbox = [int(y0 + ph.INT_TOP), int(y1 + ph.INT_TOP), int(x0 + ph.INT_LEFT), int(x1 + ph.INT_LEFT)]
    return {"transmission": t, "mask": mask, "sections": sections,
            "concealment_bbox": bbox, "concealment_mass_kg": anomaly_mass, "calibration_scale": mu_scale,
            "true_mass_kg": float(sum(s["mass_kg"] for s in sections) + anomaly_mass)}


# ---------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------
def pick_other(rng: np.random.Generator, exclude: set[str]) -> str:
    cats = [c for c in CATEGORY_KEYS if c not in exclude and c != PE]
    p = np.array([CATEGORY_PRIOR[c] for c in cats])
    return str(rng.choice(cats, p=p / p.sum()))


def pick_line(rng: np.random.Generator, category: str, secondary_rate: float = 0.0) -> str:
    cat = CATEGORIES[category]
    secondary = [ln for ln in cat.hs_lines if not ln.primary]
    if secondary and rng.random() < secondary_rate:
        return secondary[int(rng.integers(0, len(secondary)))].code
    prim = cat.primary_lines
    return prim[int(rng.integers(0, len(prim)))].code


def _noisy_packages(rng: np.random.Generator, n: int) -> int:
    # Honest declarations are imperfect: 5% have small clerical errors in the package count.
    return max(1, n + int(rng.choice([-2, -1, 1, 2]))) if rng.random() < 0.05 else max(1, n)


def make_item(line_no: int, code: str, description: str | None, packages: int, weight: float, value: float) -> dict:
    ln = hs_line(code)
    return {
        "line": line_no, "hs_code": code, "description": description or ln.description,
        "packages": int(packages), "package_type": ln.package_type,
        "gross_weight_kg": float(max(10.0, round(weight / 10.0) * 10.0)),
        "customs_value_usd": float(max(10.0, round(value, -1))),
    }


def explain_truth(kind: str, sections: list[dict], items: list[dict], extra: dict) -> str:
    """Plain-English description of what was planted, for reviewers and the evaluation report."""
    lab = lambda c: CATEGORIES[c].label.lower()
    if kind == "clean":
        return "Clean shipment: the contents match the declaration."
    if kind == "misdeclared_goods":
        return (f"Declared as {lab(sections[0]['declared_as'])}, but the container actually holds "
                f"{lab(sections[0]['category'])}.")
    if kind == "underdeclared_weight":
        return (f"Goods match the declaration, but the declared weight is only "
                f"{extra['weight_factor'] * 100:.0f}% of the true weight.")
    if kind == "undeclared_items":
        hidden = next(s for s in sections if not s["declared"])
        return (f"Declared goods are present, but an undeclared section of {lab(hidden['category'])} "
                f"is loaded at the nose of the container behind them.")
    if kind == "hs_misclassification":
        t, d = hs_line(extra["true_code"]), hs_line(extra["declared_code"])
        how = ("The description still names the real goods, so code and description contradict each other."
               if extra["hs_variant"] == "honest_description" else
               "The description was changed to match the false code.")
        return (f"{t.description} (HS {t.code}, duty {t.duty_pct:g}%) entered under HS {d.code} "
                f"'{d.description}' (duty {d.duty_pct:g}%). {how}")
    if kind == "commercial_in_personal_effects":
        block = next(s for s in sections if s.get("role") == "commercial_block")
        if extra["pe_size"] == "small":
            return (f"A few new {lab(block['category'])} cartons ({block['packages']}) are packed with personal "
                    f"effects by an importer who repeatedly claims personal-effects relief. Each shipment looks "
                    f"innocent; the pattern is only visible across trips.")
        return (f"Declared as personal effects, but a commercial quantity of {lab(block['category'])} "
                f"(about {block['packages']} identical packages) is packed among the household goods.")
    return {
        "dense_block": "A compact, very dense object is concealed among the declared goods.",
        "organic_packets": "A cluster of small uniform packets is concealed among the declared goods.",
        "false_wall": "A false wall / hidden compartment has been built at the nose of the container.",
    }[extra["concealment"]]


# ---------------------------------------------------------------------------------------
# Main generation loop
# ---------------------------------------------------------------------------------------
def _choice(rng: np.random.Generator, mix: dict[str, float]) -> str:
    keys = list(mix)
    p = np.array([mix[k] for k in keys])
    return str(rng.choice(keys, p=p / p.sum()))


def generate(cfg: SynthConfig, out_dir: Path, verbose: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "images").mkdir(exist_ok=True)
    (out_dir / "masks").mkdir(exist_ok=True)

    master = np.random.default_rng(cfg.seed)
    used: set[str] = set()
    shippers = make_traders(master, cfg.n_shippers, "shipper", used)
    companies = make_traders(master, cfg.n_consignees, "consignee", used)
    individuals = make_individuals(master, cfg.n_individuals)
    ship_w = master.gamma(0.8, 1.0, len(shippers)); ship_w /= ship_w.sum()
    comp_w = master.gamma(0.8, 1.0, len(companies)); comp_w /= comp_w.sum()
    ind_w = np.array([1.0 + t.personal_declarations_12m for t in individuals]); ind_w /= ind_w.sum()
    pe_shippers = [i for i, s in enumerate(shippers) if PE in s.specialties]   # freight forwarders

    n = cfg.n_shipments
    # Pre-sample who ships what (needed before the risk calibration).
    s_idx, main_cat, consignees = [], [], []
    for _ in range(n):
        s = int(master.choice(len(shippers), p=ship_w))
        main = str(master.choice(shippers[s].specialties)) if master.random() < 0.85 else str(
            master.choice(list(CATEGORY_KEYS), p=np.array(list(CATEGORY_PRIOR.values())) / sum(CATEGORY_PRIOR.values())))
        if main == PE:
            if PE not in shippers[s].specialties and pe_shippers:
                s = int(master.choice(pe_shippers))
            consignees.append(individuals[int(master.choice(len(individuals), p=ind_w))])
        else:
            consignees.append(companies[int(master.choice(len(companies), p=comp_w))])
        s_idx.append(s)
        main_cat.append(main)
    routes = [make_route(master, shippers[s].country) for s in s_idx]
    logits = np.array([risk_logit(shippers[s], c, shippers[s].country, r)
                       for s, c, r in zip(s_idx, consignees, routes)])
    intercept = calibrate_intercept(logits, cfg.mismatch_rate)
    p_irregular = 1.0 / (1.0 + np.exp(-(intercept + logits)))
    is_irregular = master.random(n) < p_irregular

    start = date.fromisoformat(cfg.start_date)
    n_train, n_val = int(n * cfg.split[0]), int(n * cfg.split[1])
    counts: dict[str, int] = {"clean": 0, **{k: 0 for k in MISMATCH_TYPES}}
    t0 = time.time()

    with open(out_dir / "shipments.jsonl", "w", encoding="utf-8") as fh:
        for i in range(n):
            rng = np.random.default_rng([cfg.seed, i])
            shipper: Trader = shippers[s_idx[i]]
            consignee: Trader = consignees[i]
            main = main_cat[i]
            pe = main == PE
            if is_irregular[i]:
                kind = _choice(rng, cfg.pe_mismatch_mix if pe else cfg.mismatch_mix)
            else:
                kind = "clean"

            concealment, weight_factor, value_factor = None, 1.0, 1.0
            extra: dict = {}
            if kind != "clean" and rng.random() < 0.3 and kind != "hs_misclassification":
                value_factor = float(rng.uniform(0.4, 0.7))       # undervaluation often accompanies fraud

            # ---- What is physically in the container (sections from nose to doors) -------------
            if pe:
                sections = [{"category": PE, "declared": True, "line": PE_LINE, "share": rng.uniform(0.4, 0.6)}]
                block = None
                if kind == "commercial_in_personal_effects":
                    size = "small" if rng.random() < cfg.pe_small_rate else "large"
                    extra["pe_size"] = size
                    if size == "small":       # one or two cartons of laptops: identical to an honest move
                        block = {"category": "electronics", "fixed_px": int(rng.integers(26, 40))}
                    else:
                        cat = _choice(rng, {"electronics": 0.6, "tobacco": 0.2, "textiles": 0.2})
                        block = {"category": cat, "share": rng.uniform(0.35, 0.8)}
                    block.update(declared=False, role="commercial_block", line=pick_line(rng, block["category"]))
                elif rng.random() < cfg.personal_laptop_rate:
                    # Genuine personal electronics travel with the household goods (and are relieved).
                    block = {"category": "electronics", "fixed_px": int(rng.integers(26, 40)),
                             "declared": True, "role": "personal_items", "line": PE_LINE}
                if block:
                    sections.append(block)
                    sections.append({"category": PE, "declared": True, "line": PE_LINE, "share": rng.uniform(0.4, 0.6)})
            elif kind == "misdeclared_goods":
                candidates = [a for a, covers in MISDECLARATION_COVER.items() if main in covers and a != PE]
                if candidates:
                    actual = str(rng.choice(candidates))
                else:
                    actual = _choice(rng, {"electronics": 0.35, "tobacco": 0.35, "textiles": 0.15, "machinery": 0.15})
                    main = _choice(rng, MISDECLARATION_COVER[actual])
                sections = [{"category": actual, "declared": False, "declared_as": main, "line": pick_line(rng, actual)}]
                if cfg.front_loading_rate and rng.random() < cfg.front_loading_rate:   # no draw when off (keeps v2 reproducible)
                    # Front-loading: genuine declared goods at the doors (what an examiner sees first),
                    # the real goods behind them.
                    sections[0]["share"] = rng.uniform(0.55, 0.75)
                    sections.append({"category": main, "declared": True, "line": pick_line(rng, main),
                                     "share": 1.0 - sections[0]["share"], "role": "front_load"})
            elif kind == "undeclared_items":
                hidden = pick_other(rng, {main})
                sections = [{"category": hidden, "declared": False, "line": pick_line(rng, hidden), "share": rng.uniform(0.3, 0.6)},
                            {"category": main, "declared": True, "line": pick_line(rng, main), "share": 1.0}]
                sections[1]["share"] = 1.0 - sections[0]["share"]
            elif kind == "hs_misclassification":
                pairs = [ln.code for ln in CATEGORIES[main].primary_lines if ln.code in MISCLASSIFICATION_PAIRS]
                if not pairs:   # e.g. liquids have no classic pair: switch to goods that do
                    main = _choice(rng, {"electronics": 0.35, "textiles": 0.25, "tobacco": 0.15,
                                         "foodstuffs": 0.1, "machinery": 0.05, "furniture": 0.05, "ceramics": 0.05})
                    pairs = [ln.code for ln in CATEGORIES[main].primary_lines if ln.code in MISCLASSIFICATION_PAIRS]
                true_code = str(rng.choice(pairs))
                extra.update(true_code=true_code, declared_code=MISCLASSIFICATION_PAIRS[true_code],
                             hs_variant="honest_description" if rng.random() < cfg.hs_honest_rate else "matched_description")
                sections = [{"category": main, "declared": True, "line": true_code}]
            else:
                lines = [pick_line(rng, main, cfg.secondary_line_rate if kind == "clean" else 0.0)]
                sections = [{"category": main, "declared": True, "line": lines[0]}]
                if kind == "clean" and rng.random() < cfg.mixed_load_rate:
                    other = pick_other(rng, {main})
                    sections[0]["share"] = rng.uniform(0.45, 0.7)
                    sections.append({"category": other, "declared": True, "line": pick_line(rng, other),
                                     "share": 1.0 - sections[0]["share"]})
                if kind == "concealment":
                    concealment = _choice(rng, CONCEALMENT_KINDS)
                elif kind == "underdeclared_weight":
                    weight_factor = float(rng.uniform(*cfg.underdeclare_range))
            if pe and kind == "concealment":
                concealment = _choice(rng, CONCEALMENT_KINDS)
            if pe and kind == "underdeclared_weight":
                weight_factor = float(rng.uniform(*cfg.underdeclare_range))
            extra.update(weight_factor=weight_factor, concealment=concealment)

            scan = render_scan(rng, sections, concealment, cfg)

            # ---- True value and duty of what is really there --------------------------------------
            for s in scan["sections"]:
                lo, hi = value_range(s["line"])
                s["true_value_usd"] = round(s["mass_kg"] * rng.uniform(lo, hi), 2)
                s["duty_pct"] = hs_line(s["line"]).duty_pct
            true_duty = sum(s["true_value_usd"] * s["duty_pct"] / 100 for s in scan["sections"])

            # ---- What the declarant claims -----------------------------------------------------
            items: list[dict] = []
            if pe:
                mass = sum(s["mass_kg"] for s in scan["sections"])
                lo, hi = value_range(PE_LINE)
                w = mass * rng.normal(1.0, 0.03) * weight_factor
                items.append(make_item(1, PE_LINE, None, _noisy_packages(rng, sum(s["packages"] for s in scan["sections"])),
                                       w, w * rng.uniform(lo, hi) * value_factor))
            elif kind == "misdeclared_goods":
                # Everything (hidden goods and any front-loaded cover goods) is declared as the cover goods.
                s = scan["sections"][0]
                code = pick_line(rng, s["declared_as"])
                mass = sum(x["mass_kg"] for x in scan["sections"])
                w = mass * rng.normal(1.0, 0.03)
                lo, hi = value_range(code)
                items.append(make_item(1, code, None, _noisy_packages(rng, sum(x["packages"] for x in scan["sections"])),
                                       w, w * rng.uniform(lo, hi) * value_factor))
            elif kind == "hs_misclassification":
                s = scan["sections"][0]
                code = extra["declared_code"]
                desc = hs_line(extra["true_code"]).description if extra["hs_variant"] == "honest_description" else None
                w = s["mass_kg"] * rng.normal(1.0, 0.03)
                if extra["hs_variant"] == "honest_description":
                    value = s["true_value_usd"] * rng.normal(1.0, 0.02)
                else:                           # value made to look typical for the false code
                    lo, hi = value_range(code)
                    value = w * rng.uniform(lo, hi)
                items.append(make_item(1, code, desc, _noisy_packages(rng, s["packages"]), w, value))
            else:
                for s in scan["sections"]:
                    if not s["declared"]:
                        continue
                    w = s["mass_kg"] * rng.normal(1.0, 0.03) * weight_factor
                    v = s["true_value_usd"] * rng.normal(1.0, 0.02) * weight_factor * value_factor
                    items.append(make_item(len(items) + 1, s["line"], None, _noisy_packages(rng, s["packages"]), w, v))
            declared_duty = sum(it["customs_value_usd"] * hs_line(it["hs_code"]).duty_pct / 100 for it in items)
            revenue = max(0.0, true_duty - declared_duty) if kind != "clean" else 0.0
            counts[kind] += 1

            sid = f"CL-{i + 1:06d}"
            arrival = start + timedelta(days=int(i * cfg.days / n))
            split = "train" if i < n_train else ("val" if i < n_train + n_val else "test")
            Image.fromarray(ph.transmission_to_uint16(scan["transmission"])).save(out_dir / "images" / f"{sid}.png")
            Image.fromarray(scan["mask"]).save(out_dir / "masks" / f"{sid}.png")

            record = {
                "shipment_id": sid,
                "split": split,
                "scan": {"image": f"images/{sid}.png", "mask": f"masks/{sid}.png",
                         "height": ph.IMG_H, "width": ph.IMG_W, "scanner": "synthetic-mev-portal-v1"},
                "declaration": {
                    "declaration_id": f"DEC-{arrival.year}-{i + 1:06d}",
                    "container_id": container_id(rng),
                    "container_type": "40ft dry (40GP)",
                    "arrival_date": arrival.isoformat(),
                    "origin_country": shipper.country,
                    "port_of_loading": COUNTRIES[shipper.country][0],
                    "transshipment_ports": routes[i],
                    "port_of_discharge": PORT_OF_DISCHARGE,
                    "shipper_id": shipper.trader_id,
                    "consignee_id": consignee.trader_id,
                    "regime": "personal_effects_relief" if pe else "commercial_import",
                    "items": items,
                    "total_packages": int(sum(it["packages"] for it in items)),
                    "total_gross_weight_kg": float(sum(it["gross_weight_kg"] for it in items)),
                    "total_customs_value_usd": float(sum(it["customs_value_usd"] for it in items)),
                    "total_declared_duty_usd": round(declared_duty, 2),
                },
                "shipper": shipper.public(),
                "consignee": consignee.public(),
                "ground_truth": {
                    "is_irregular": kind != "clean",
                    "irregularity_type": kind,
                    "concealment_kind": concealment,
                    "hs_variant": extra.get("hs_variant"),
                    "pe_size": extra.get("pe_size"),
                    "explanation": explain_truth(kind, scan["sections"], items, extra),
                    "sections": scan["sections"],
                    "true_mass_kg": round(scan["true_mass_kg"], 1),
                    "concealment_bbox": scan["concealment_bbox"],
                    "concealment_mass_kg": round(scan["concealment_mass_kg"], 1),
                    "weight_factor": weight_factor,
                    "value_factor": value_factor,
                    "true_duty_usd": round(true_duty, 2),
                    "declared_duty_usd": round(declared_duty, 2),
                    "revenue_at_risk_usd": round(revenue, 2),
                    "prohibited_goods": kind == "concealment",
                    "scanner_calibration_scale": round(scan["calibration_scale"], 4),
                    "latent_irregularity_probability": round(float(p_irregular[i]), 4),
                },
            }
            fh.write(json.dumps(record) + "\n")
            if verbose and (i + 1) % 500 == 0:
                print(f"  {i + 1}/{n} shipments  ({time.time() - t0:.0f}s)")

    manifest = {
        "dataset": "cargolens-synthetic",
        "generator_version": __version__,
        "created_unix": int(time.time()),
        "config": asdict(cfg),
        "counts": counts,
        "splits": {"train": n_train, "val": n_val, "test": n - n_train - n_val},
        "label_map": {"air": LABEL_AIR, "container": LABEL_STRUCTURE, "concealment": LABEL_CONCEALMENT,
                      **{f"goods:{c}": v for c, v in CATEGORY_LABEL.items()}},
        "physics": {"mu_m_cm2_per_g": ph.MU_M, "i0_counts": ph.I0, "pixel_area_cm2": ph.PIXEL_AREA_CM2,
                    "image_hw": [ph.IMG_H, ph.IMG_W]},
        "note": "Fully synthetic. All countries, ports, companies, people and containers are fictional; "
                "duty rates are a fictional tariff.",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if verbose:
        print(f"Done: {n} shipments in {time.time() - t0:.0f}s -> {out_dir}")
        print("Counts:", counts)
    return manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Generate the synthetic CargoLens dataset.")
    ap.add_argument("--n", type=int, default=SynthConfig.n_shipments)
    ap.add_argument("--seed", type=int, default=SynthConfig.seed)
    ap.add_argument("--mismatch-rate", type=float, default=SynthConfig.mismatch_rate)
    ap.add_argument("--out", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--difficulty", choices=["standard", "stress"], default="standard")
    args = ap.parse_args(argv)
    if args.difficulty == "stress":
        cfg = stress_config(args.n, args.seed)
    else:
        cfg = SynthConfig(n_shipments=args.n, seed=args.seed, mismatch_rate=args.mismatch_rate)
    generate(cfg, args.out)
    if not args.no_preview:
        from .preview import contact_sheet
        path = contact_sheet(args.out)
        print(f"Preview: {path}")


if __name__ == "__main__":
    main()
