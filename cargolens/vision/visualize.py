"""Case-file images: scan, model goods map, concealment heatmap and reason cards in one PNG.

    python -m cargolens.vision.visualize CL-003512 CL-003600 ...   (test-split IDs recommended)

For human review before the web app exists, and as dissertation figures. The dashed white
box marks the TRUE concealment (ground truth) so a reviewer can judge the heatmap; the app
itself never shows ground truth.
"""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..catalog import CATEGORIES, CATEGORY_KEYS
from ..pipeline import analyze
from ..synth import physics as ph
from ..synth.preview import display_image
from .infer import ScanModel
from .unet import CONCEALMENT_CLASS

SCALE = 2
SEV_COLOUR = {"high": (239, 68, 68), "medium": (245, 158, 11), "low": (59, 130, 246), "info": (148, 163, 184)}


def _hex(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _font(size: int):
    try:
        return ImageFont.truetype("segoeui.ttf", size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def class_overlay(base: np.ndarray, probs: np.ndarray) -> Image.Image:
    rgb = np.stack([base] * 3, -1).astype(np.float32)
    pred = probs.argmax(0)
    for k, cat in enumerate(CATEGORY_KEYS):
        m = pred == 2 + k
        rgb[m] = 0.45 * rgb[m] + 0.55 * np.array(_hex(CATEGORIES[cat].color))
    m = pred == CONCEALMENT_CLASS
    rgb[m] = 0.3 * rgb[m] + 0.7 * np.array([239, 68, 68])
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8))


def heat_overlay(base: np.ndarray, p: np.ndarray) -> Image.Image:
    rgb = np.stack([base] * 3, -1).astype(np.float32) * 0.6
    heat = np.stack([255 * np.clip(p * 1.6, 0, 1), 255 * np.clip(p * 1.6 - 0.6, 0, 1), 40 * p], -1)
    a = np.clip(p * 1.4, 0, 1)[..., None]
    return Image.fromarray((rgb * (1 - a) + heat * a).clip(0, 255).astype(np.uint8))


def case_file(record: dict, t: np.ndarray, probs: np.ndarray, analysis: dict, risk: dict | None = None) -> Image.Image:
    W = ph.IMG_W * SCALE
    base = display_image(t)
    panels = [("X-ray scan", Image.fromarray(base).convert("RGB")),
              ("Model goods map", class_overlay(base, probs)),
              ("Concealment heatmap", heat_overlay(base, probs[CONCEALMENT_CLASS]))]
    f_title, f_body, f_small = _font(20), _font(15), _font(13)
    head_h, lab_h, pan_h = 70, 24, ph.IMG_H * SCALE
    flags = analysis["flags"]
    card_lines = sum(1 + len(textwrap.wrap(f["explanation"], 120)) for f in flags) or 1
    H = head_h + 3 * (lab_h + pan_h) + 40 + card_lines * 20 + (210 if risk else 0) + 30
    img = Image.new("RGB", (W + 40, H), (15, 23, 42))
    d = ImageDraw.Draw(img)

    dec = record["declaration"]
    d.text((20, 14), f"{record['shipment_id']} · {dec['container_id']} · {dec['origin_country']} → {dec['port_of_discharge']}",
           fill=(241, 245, 249), font=f_title)
    items = "; ".join(f"{it['description']} ({it['packages']} {it['package_type']}s, {it['gross_weight_kg']:,.0f} kg)" for it in dec["items"])
    d.text((20, 42), f"Declared: {items}"[:150], fill=(148, 163, 184), font=f_small)

    y = head_h
    gt_box = record.get("ground_truth", {}).get("concealment_bbox")
    for i, (label, im) in enumerate(panels):
        d.text((20, y + 2), label, fill=(203, 213, 225), font=f_body)
        y += lab_h
        im = im.resize((W, pan_h), Image.NEAREST)
        dd = ImageDraw.Draw(im)
        if i == 2:
            for r in analysis["scan"]["concealment"]["regions"]:
                y0, y1, x0, x1 = (v * SCALE for v in r["bbox"])
                dd.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], outline=(250, 204, 21), width=2)
            if gt_box:
                y0, y1, x0, x1 = (v * SCALE for v in gt_box)
                for xx in range(x0 - 4, x1 + 4, 6):
                    dd.line([xx, y0 - 4, xx + 3, y0 - 4], fill="white"); dd.line([xx, y1 + 4, xx + 3, y1 + 4], fill="white")
                for yy in range(y0 - 4, y1 + 4, 6):
                    dd.line([x0 - 4, yy, x0 - 4, yy + 3], fill="white"); dd.line([x1 + 4, yy, x1 + 4, yy + 3], fill="white")
        if i == 1:
            for s in analysis["scan"]["sections"]:
                dd.text((s["x0"] * SCALE + 4, ph.INT_TOP * SCALE + 2), f"{s['label']} {s['confidence']:.2f}",
                        fill=(255, 255, 255), font=f_small)
        img.paste(im, (20, y))
        y += pan_h
    y += 14
    w = analysis["weight"]["evidence"]
    d.text((20, y), f"Weight: declared {w['declared_kg']:,} kg · scan {w['scan_estimate_kg']:,} kg "
                    f"({w['difference_pct']:+.0f}%, {w['z_score']:+.1f} sigma)", fill=(203, 213, 225), font=f_body)
    y += 26
    for f in flags:
        c = SEV_COLOUR[f["severity"]]
        d.rectangle([20, y + 3, 30, y + 15], fill=c)
        d.text((38, y), f"{f['severity'].upper()} · {f['title']}  [{f['source']}]", fill=c, font=f_body)
        y += 20
        for line in textwrap.wrap(f["explanation"], 120):
            d.text((38, y), line, fill=(203, 213, 225), font=f_small)
            y += 20
    if not flags:
        d.text((20, y), "No mismatch flags.", fill=(134, 239, 172), font=f_body)
        y += 20
    if risk:
        y += 12
        d.text((20, y), f"Risk score {risk['risk_score']} / 100  ({risk['band']} band) - top factors:",
               fill=(241, 245, 249), font=f_title)
        y += 32
        mx = max(abs(x["contribution"]) for x in risk["top_factors"]) or 1
        for fct in risk["top_factors"]:
            c = (239, 68, 68) if fct["contribution"] > 0 else (34, 197, 94)
            bar = int(220 * abs(fct["contribution"]) / mx)
            d.rectangle([20, y + 4, 20 + bar, y + 16], fill=c)
            d.text((250, y), f"{fct['label']}: {fct['value']}  ({fct['direction']})", fill=(203, 213, 225), font=f_small)
            y += 24
    return img


def main(ids: list[str], data_dir: Path = Path("data/synthetic/v2"), out_dir: Path = Path("data/casefiles")) -> None:
    from ..risk.model import RiskModel
    model = ScanModel("models/unet_full.pt")
    risk = RiskModel("models/risk_xgb.json") if Path("models/risk_xgb.json").exists() else None
    recs = {json.loads(l)["shipment_id"]: json.loads(l) for l in open(data_dir / "shipments.jsonl", encoding="utf-8")}
    out_dir.mkdir(parents=True, exist_ok=True)
    for sid in ids:
        r = recs[sid]
        t = ph.uint16_to_transmission(np.asarray(Image.open(data_dir / r["scan"]["image"])))
        probs = model.predict([t])[0]
        a = analyze(r, t, probs)
        rk = risk.explain(a["features"]) if risk else None
        p = out_dir / f"{sid}.png"
        case_file(r, t, probs, a, rk).save(p)
        print(p)


if __name__ == "__main__":
    main(sys.argv[1:])
