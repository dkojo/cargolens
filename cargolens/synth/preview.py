"""Contact sheet of generated scans for human review (python -m cargolens.synth.preview data/synthetic/v2)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import physics as ph


def display_image(t: np.ndarray) -> np.ndarray:
    """Log-compress transmission for viewing: white = empty, black = saturated (dense)."""
    x = -np.log(np.clip(t, ph.T_FLOOR, 1.0)) / -np.log(ph.T_FLOOR)
    return (255 * (1.0 - np.clip(x, 0, 1) ** 0.5)).astype(np.uint8)


def contact_sheet(data_dir: Path, per_type: int = 3, out_name: str = "preview.png") -> Path:
    data_dir = Path(data_dir)
    records = [json.loads(line) for line in open(data_dir / "shipments.jsonl", encoding="utf-8")]
    order = ["clean", "misdeclared_goods", "underdeclared_weight", "concealment", "undeclared_items", "hs_misclassification", "commercial_in_personal_effects"]
    chosen = []
    for kind in order:
        chosen += [r for r in records if r["ground_truth"]["irregularity_type"] == kind][:per_type * (2 if kind == "clean" else 1)]

    try:
        font = ImageFont.load_default(size=13)
    except TypeError:                       # older Pillow
        font = ImageFont.load_default()
    cap_h, pad = 34, 8
    tile_w, tile_h = ph.IMG_W, ph.IMG_H + cap_h
    cols = 2
    rows = (len(chosen) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tile_w + pad) + pad, rows * (tile_h + pad) + pad), (24, 28, 36))
    draw = ImageDraw.Draw(sheet)

    for k, r in enumerate(chosen):
        t = ph.uint16_to_transmission(np.asarray(Image.open(data_dir / r["scan"]["image"])))
        tile = Image.fromarray(display_image(t)).convert("RGB")
        gt = r["ground_truth"]
        if gt["concealment_bbox"]:
            y0, y1, x0, x1 = gt["concealment_bbox"]
            ImageDraw.Draw(tile).rectangle([x0 - 1, y0 - 1, x1, y1], outline=(239, 68, 68), width=1)
        cx = pad + (k % cols) * (tile_w + pad)
        cy = pad + (k // cols) * (tile_h + pad)
        sheet.paste(tile, (cx, cy))
        dec = r["declaration"]
        desc = "; ".join(f"{it['description']} x{it['packages']}" for it in dec["items"])
        est = ph.estimate_cargo_mass_kg(t)["mass_kg"]
        colour = (134, 239, 172) if gt["irregularity_type"] == "clean" else (252, 165, 165)
        draw.text((cx, cy + ph.IMG_H + 2), f"{r['shipment_id']}  [{gt['irregularity_type']}]  declared: {desc}"[:84],
                  fill=colour, font=font)
        draw.text((cx, cy + ph.IMG_H + 17),
                  f"declared {dec['total_gross_weight_kg']:,.0f} kg | scan est. {est:,.0f} kg | true {gt['true_mass_kg']:,.0f} kg",
                  fill=(203, 213, 225), font=font)

    out = data_dir / out_name
    sheet.save(out)
    return out


if __name__ == "__main__":
    print(contact_sheet(Path(sys.argv[1] if len(sys.argv) > 1 else "data/synthetic/v2")))
