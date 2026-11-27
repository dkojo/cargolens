"""Generate the synthetic CargoLens dataset.

Usage:
    python -m cargolens.synth.generate --n 4000 --out data/synthetic/v1

Output layout (everything is reproducible from the seed; nothing here is real data):
    images/<id>.png      16-bit transmission scan (bright = little material, dark = dense)
    masks/<id>.png       8-bit label map: 0 air, 1 container, 10+k goods category k, 200 concealment
    shipments.jsonl      one record per shipment: scan paths, declaration, trader context, ground truth
    manifest.json        configuration, counts and version, so every figure can be traced to its data
    preview.png          contact sheet for human review

Ground truth is kept in a separate `ground_truth` block of each record. Models and the UI may
only read `declaration`, `shipper`, `consignee` and the scan. The evaluation code reads the
ground truth.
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
from ..catalog import CATEGORIES, CATEGORY_KEYS, CATEGORY_PRIOR, MISDECLARATION_COVER
from . import physics as ph
from .anomalies import CONCEALMENT_KINDS, add_dense_block, add_false_wall, add_organic_packets
from .context import (COUNTRIES, PORT_OF_DISCHARGE, Trader, calibrate_intercept, make_route,
                      make_traders, risk_logit)
from .textures import RENDERERS

LABEL_AIR, LABEL_STRUCTURE, LABEL_CONCEALMENT = 0, 1, 200
CATEGORY_LABEL = {c: 10 + i for i, c in enumerate(CATEGORY_KEYS)}

MISMATCH_TYPES = ("misdeclared_goods", "underdeclared_weight", "concealment", "undeclared_items")


@dataclass
class SynthConfig:
    n_shipments: int = 4000
    seed: int = 20261127
    # Irregularities are deliberately over-represented (real-world rates are often ~1-3%),
    # so the models see enough positive examples. Evaluation re-weights to realistic
    # prevalence when computing cost-effectiveness figures (see docs/DECISIONS.md, D-006).
    mismatch_rate: float = 0.20
    mismatch_mix: dict[str, float] = field(default_factory=lambda: {
        "misdeclared_goods": 0.25, "underdeclared_weight": 0.25,
        "concealment": 0.30, "undeclared_items": 0.20,
    })
    mixed_load_rate: float = 0.15          # honest consolidated loads with two declared goods lines
    n_shippers: int = 400
    n_consignees: int = 300
    start_date: str = "2026-09-01"
    days: int = 91
    split: tuple[float, float, float] = (0.70, 0.15, 0.15)   # chronological train / val / test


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
def render_scan(rng: np.random.Generator, sections: list[dict], concealment: str | None) -> dict:
    """Render a full scan.

    `sections` is an ordered list of {"category", "declared"} dicts from the nose (front wall,
    left of the image) to the doors (right). The function fills in pixel extents, package
    counts and true masses.
    """
    interior = np.zeros((ph.INT_H, ph.INT_W), np.float32)     # true areal density (defines true mass)
    material = np.ones((ph.INT_H, ph.INT_W), np.float32)      # per-pixel attenuation factor of the material there
    labels = np.zeros((ph.INT_H, ph.INT_W), np.uint8)

    wall_w = int(rng.integers(8, 18)) if concealment == "false_wall" else 0
    start = wall_w + (1 if wall_w else 0)
    usable = int((ph.INT_W - start) * rng.uniform(0.60, 0.97))

    if len(sections) == 1:
        shares = [1.0]
    else:
        first = rng.uniform(0.3, 0.6) if not sections[0]["declared"] else rng.uniform(0.45, 0.7)
        shares = [first, 1.0 - first]

    x = start
    for sec, share in zip(sections, shares):
        length = max(30, int(usable * share))
        length = min(length, ph.INT_W - x)
        d_sec, units = RENDERERS[sec["category"]](rng, ph.INT_H, length)
        interior[:, x:x + length] += d_sec
        labels[:, x:x + length][d_sec > 1.0] = CATEGORY_LABEL[sec["category"]]
        material[:, x:x + length][d_sec > 1.0] = ph.MATERIAL_MU_FACTOR[sec["category"]]
        sec.update(x0=x + ph.INT_LEFT, x1=x + length + ph.INT_LEFT, packages=int(units),
                   mass_kg=float(d_sec.sum() * ph.PIXEL_AREA_CM2 / 1000.0))
        x += length + int(rng.integers(0, 4))
    cargo_end = min(x, ph.INT_W)

    # Respect the container's payload limit.
    total = sum(s["mass_kg"] for s in sections)
    if total > ph.MAX_PAYLOAD_KG:
        scale = ph.MAX_PAYLOAD_KG * rng.uniform(0.90, 0.99) / total
        interior *= scale
        for s in sections:
            s["mass_kg"] *= scale

    bbox_int, anomaly_mass = None, 0.0
    if concealment:
        before = interior.copy()
        if concealment == "dense_block":
            bbox_int = add_dense_block(rng, interior, cargo_end)
        elif concealment == "organic_packets":
            bbox_int = add_organic_packets(rng, interior, cargo_end)
        else:
            bbox_int = add_false_wall(rng, interior, wall_w)
        added = interior - before
        labels[added > 1.0] = LABEL_CONCEALMENT
        anomaly_mass = float(added.sum() * ph.PIXEL_AREA_CM2 / 1000.0)

    full = ph.structure_map()
    full[ph.INT_TOP:ph.INT_BOTTOM, ph.INT_LEFT:ph.INT_RIGHT] += interior * material
    mu_scale = float(rng.normal(1.0, ph.CALIBRATION_DRIFT_SD))
    t = ph.to_transmission(full, rng, mu_scale)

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
# Declarations
# ---------------------------------------------------------------------------------------
def declare_item(rng: np.random.Generator, line_no: int, category: str, packages: int, mass_kg: float,
                 weight_factor: float = 1.0, value_factor: float = 1.0, package_noise: bool = True) -> dict:
    cat = CATEGORIES[category]
    hs = cat.hs_lines[int(rng.integers(0, len(cat.hs_lines)))]
    # Honest declarations are still imperfect: weights are rounded and estimated, and package
    # counts occasionally have small clerical errors. The matcher must tolerate this noise.
    weight = mass_kg * rng.normal(1.0, 0.03) * weight_factor
    pk = packages
    if package_noise and rng.random() < 0.05:
        pk = max(1, packages + int(rng.choice([-2, -1, 1, 2])))
    lo, hi = cat.value_usd_per_kg
    value = weight * rng.uniform(lo, hi) * value_factor
    return {
        "line": line_no, "hs_code": hs.code, "description": hs.description,
        "packages": int(pk), "package_type": hs.package_type,
        "gross_weight_kg": float(round(weight / 10.0) * 10.0),
        "customs_value_usd": float(round(value, -1)),
    }


def pick_other(rng: np.random.Generator, exclude: set[str]) -> str:
    cats = [c for c in CATEGORY_KEYS if c not in exclude]
    p = np.array([CATEGORY_PRIOR[c] for c in cats])
    return str(rng.choice(cats, p=p / p.sum()))


def explain_truth(kind: str, declared: list[str], actual: list[dict], extra: dict) -> str:
    """Plain-English description of what was planted, for reviewers and the evaluation report."""
    lab = lambda c: CATEGORIES[c].label.lower()
    if kind == "clean":
        return "Clean shipment: the contents match the declaration."
    if kind == "misdeclared_goods":
        return (f"Declared as {lab(declared[0])}, but the container actually holds "
                f"{lab(actual[0]['category'])}.")
    if kind == "underdeclared_weight":
        return (f"Goods match the declaration, but the declared weight is only "
                f"{extra['weight_factor'] * 100:.0f}% of the true weight.")
    if kind == "undeclared_items":
        hidden = next(s for s in actual if not s["declared"])
        return (f"Declared goods are present, but an undeclared section of {lab(hidden['category'])} "
                f"is loaded at the nose of the container behind them.")
    return {
        "dense_block": "A compact, very dense object is concealed among the declared goods.",
        "organic_packets": "A cluster of small uniform packets is concealed among the declared goods.",
        "false_wall": "A false wall / hidden compartment has been built at the nose of the container.",
    }[extra["concealment"]]


# ---------------------------------------------------------------------------------------
# Main generation loop
# ---------------------------------------------------------------------------------------
def generate(cfg: SynthConfig, out_dir: Path, verbose: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "images").mkdir(exist_ok=True)
    (out_dir / "masks").mkdir(exist_ok=True)

    master = np.random.default_rng(cfg.seed)
    used: set[str] = set()
    shippers = make_traders(master, cfg.n_shippers, "shipper", used)
    consignees = make_traders(master, cfg.n_consignees, "consignee", used)
    # Some traders ship far more often than others.
    ship_w = master.gamma(0.8, 1.0, len(shippers)); ship_w /= ship_w.sum()
    cons_w = master.gamma(0.8, 1.0, len(consignees)); cons_w /= cons_w.sum()

    n = cfg.n_shipments
    s_idx = master.choice(len(shippers), size=n, p=ship_w)
    c_idx = master.choice(len(consignees), size=n, p=cons_w)
    routes = [make_route(master, shippers[s].country) for s in s_idx]
    logits = np.array([risk_logit(shippers[s], consignees[c], shippers[s].country, r)
                       for s, c, r in zip(s_idx, c_idx, routes)])
    intercept = calibrate_intercept(logits, cfg.mismatch_rate)
    p_irregular = 1.0 / (1.0 + np.exp(-(intercept + logits)))
    is_irregular = master.random(n) < p_irregular
    mix_keys = list(cfg.mismatch_mix)
    mix_p = np.array([cfg.mismatch_mix[k] for k in mix_keys]); mix_p /= mix_p.sum()

    start = date.fromisoformat(cfg.start_date)
    n_train, n_val = int(n * cfg.split[0]), int(n * cfg.split[1])
    counts: dict[str, int] = {"clean": 0, **{k: 0 for k in MISMATCH_TYPES}}
    t0 = time.time()

    with open(out_dir / "shipments.jsonl", "w", encoding="utf-8") as fh:
        for i in range(n):
            rng = np.random.default_rng([cfg.seed, i])
            shipper: Trader = shippers[s_idx[i]]
            consignee: Trader = consignees[c_idx[i]]
            kind = str(rng.choice(mix_keys, p=mix_p)) if is_irregular[i] else "clean"
            counts[kind] += 1

            # What the shipper says they are sending: usually one of their specialties.
            main = str(rng.choice(shipper.specialties)) if rng.random() < 0.85 else pick_other(rng, set())
            declared_cats = [main]
            if kind == "clean" and rng.random() < cfg.mixed_load_rate:
                declared_cats.append(pick_other(rng, {main}))

            concealment = None
            weight_factor, value_factor = 1.0, 1.0
            if kind == "misdeclared_goods":
                # Choose actual goods for which the declared category is a typical "cover".
                candidates = [a for a, covers in MISDECLARATION_COVER.items() if main in covers]
                if candidates:
                    actual_cat = str(rng.choice(candidates))
                else:
                    # The shipper's usual goods are not a plausible cover for anything (no one
                    # declares cigarettes to hide textiles), so they pick a profitable pair instead.
                    actual_cat = str(rng.choice(["electronics", "tobacco", "textiles", "machinery"],
                                                p=[0.35, 0.35, 0.15, 0.15]))
                    covers = MISDECLARATION_COVER[actual_cat]
                    main = str(rng.choice(list(covers), p=np.array(list(covers.values())) / sum(covers.values())))
                    declared_cats = [main]
                sections = [{"category": actual_cat, "declared": False, "declared_as": main}]
            elif kind == "undeclared_items":
                hidden = pick_other(rng, {main})
                sections = [{"category": hidden, "declared": False},
                            {"category": main, "declared": True}]
            else:
                sections = [{"category": c, "declared": True} for c in declared_cats]
                if kind == "concealment":
                    keys = list(CONCEALMENT_KINDS)
                    cp = np.array([CONCEALMENT_KINDS[k] for k in keys])
                    concealment = str(rng.choice(keys, p=cp / cp.sum()))
                elif kind == "underdeclared_weight":
                    weight_factor = float(rng.uniform(0.55, 0.85))
            if kind != "clean" and rng.random() < 0.3:
                value_factor = float(rng.uniform(0.4, 0.7))       # undervaluation often accompanies fraud

            scan = render_scan(rng, sections, concealment)

            # Build the declaration from what the declarant claims.
            items = []
            for sec in scan["sections"]:
                if kind == "misdeclared_goods":
                    items.append(declare_item(rng, len(items) + 1, sec["declared_as"], sec["packages"],
                                              sec["mass_kg"], value_factor=value_factor))
                elif sec["declared"]:
                    items.append(declare_item(rng, len(items) + 1, sec["category"], sec["packages"],
                                              sec["mass_kg"], weight_factor, value_factor))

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
                    "items": items,
                    "total_packages": int(sum(it["packages"] for it in items)),
                    "total_gross_weight_kg": float(sum(it["gross_weight_kg"] for it in items)),
                    "total_customs_value_usd": float(sum(it["customs_value_usd"] for it in items)),
                },
                "shipper": shipper.public(),
                "consignee": consignee.public(),
                "ground_truth": {
                    "is_irregular": kind != "clean",
                    "irregularity_type": kind,
                    "concealment_kind": concealment,
                    "explanation": explain_truth(kind, declared_cats, scan["sections"],
                                                 {"weight_factor": weight_factor, "concealment": concealment}),
                    "sections": [{k: v for k, v in s.items()} for s in scan["sections"]],
                    "true_mass_kg": round(scan["true_mass_kg"], 1),
                    "concealment_bbox": scan["concealment_bbox"],
                    "concealment_mass_kg": round(scan["concealment_mass_kg"], 1),
                    "weight_factor": weight_factor,
                    "value_factor": value_factor,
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
        "note": "Fully synthetic. All countries, ports, companies and containers are fictional.",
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
    ap.add_argument("--out", type=Path, default=Path("data/synthetic/v1"))
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args(argv)
    cfg = SynthConfig(n_shipments=args.n, seed=args.seed, mismatch_rate=args.mismatch_rate)
    generate(cfg, args.out)
    if not args.no_preview:
        from .preview import contact_sheet
        path = contact_sheet(args.out)
        print(f"Preview: {path}")


if __name__ == "__main__":
    main()
