"""Run the scan model and summarise its per-pixel output into officer-readable evidence.

The summary answers three questions, each backed by pixels the UI can highlight:
  1. What goods does the scan show, and in what proportions (by area and by mass)?
  2. How is the load laid out from the nose to the doors (sections)?
  3. Are there regions that look like concealment, and where?
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from scipy import ndimage

from ..catalog import CATEGORIES, CATEGORY_KEYS
from ..synth import physics as ph
from .data import scan_to_input
from .unet import CONCEALMENT_CLASS, GOODS_CLASSES, N_CLASSES, UNet

MIN_SECTION_PX = 12          # shorter runs of columns are merged into a neighbour (about 30 cm)
MIN_COLUMN_CARGO_PX = 4      # a column needs this many cargo pixels to count as loaded
CONCEAL_PROB = 0.5
CONCEAL_MIN_AREA = 8         # pixels (about 50 cm^2); smaller blobs are treated as noise


class ScanModel:
    def __init__(self, path: str | Path, device: str | None = None):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        ckpt = torch.load(path, map_location=self.device, weights_only=False)
        self.model = UNet().to(self.device)
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval()
        self.name = ckpt.get("name", Path(path).stem)
        self.train_ids = set(ckpt.get("train_ids", []))
        self.val_metrics = ckpt.get("val_metrics", {})

    @torch.no_grad()
    def predict(self, transmissions: list[np.ndarray]) -> np.ndarray:
        """Softmax probabilities, shape (N, 11, H, W), float32."""
        x = torch.from_numpy(np.stack([scan_to_input(t) for t in transmissions]))[:, None].to(self.device)
        return torch.softmax(self.model(x), 1).cpu().numpy().astype(np.float32)


def _sections(pred_int: np.ndarray, probs_int: np.ndarray, mass_map: np.ndarray) -> list[dict]:
    """Collapse the per-pixel map into left-to-right sections of one goods type each."""
    w = pred_int.shape[1]
    goods = np.isin(pred_int, GOODS_CLASSES)
    col_cls = np.full(w, -1)
    for x in range(w):
        g = pred_int[:, x][goods[:, x]]
        if len(g) >= MIN_COLUMN_CARGO_PX:
            col_cls[x] = np.bincount(g, minlength=N_CLASSES).argmax()
    # Run-length encode, then absorb short runs into the previous run.
    runs = []
    for x in range(w):
        if runs and runs[-1][0] == col_cls[x]:
            runs[-1][2] = x + 1
        else:
            runs.append([col_cls[x], x, x + 1])
    # Bridge short air gaps (the spaces between pallets or bales) when the same goods continue
    # on both sides, so one load is reported as one section.
    for k in range(1, len(runs) - 1):
        if runs[k][0] == -1 and runs[k][2] - runs[k][1] < MIN_SECTION_PX and runs[k - 1][0] == runs[k + 1][0]:
            runs[k][0] = runs[k - 1][0]
    merged: list[list[int]] = []
    for r in runs:
        if merged and (r[2] - r[1] < MIN_SECTION_PX) and r[0] != -1:
            merged[-1][2] = r[2]
        elif merged and merged[-1][0] == r[0]:
            merged[-1][2] = r[2]
        else:
            merged.append(r)
    out = []
    for cls, x0, x1 in merged:
        if cls < 0 or x1 - x0 < MIN_SECTION_PX:
            continue
        region = goods[:, x0:x1] & (pred_int[:, x0:x1] == cls)
        conf = float(probs_int[cls, :, x0:x1][region].mean()) if region.any() else 0.0
        cat = CATEGORY_KEYS[cls - 2]
        out.append({
            "category": cat, "label": CATEGORIES[cat].label,
            "x0": int(x0 + ph.INT_LEFT), "x1": int(x1 + ph.INT_LEFT),
            "length_m": round((x1 - x0) * ph.PX_W_CM / 100, 2),
            "confidence": round(conf, 3),
            "mass_kg": round(float(mass_map[:, x0:x1][goods[:, x0:x1]].sum())),
        })
    return out


def summarize(probs: np.ndarray, t: np.ndarray) -> dict:
    """Turn one scan's probability map (11, H, W) into structured, explainable evidence."""
    sl = (slice(ph.INT_TOP, ph.INT_BOTTOM), slice(ph.INT_LEFT, ph.INT_RIGHT))
    probs_int = probs[:, sl[0], sl[1]]
    pred_int = probs_int.argmax(0)

    # Mass per pixel from physics (kg), used to weight the composition by mass, the way
    # declarations state weight.
    d_hat = ph.areal_density_from_transmission(t) - ph.structure_map()
    mass_map = np.clip(d_hat[sl], 0, None) * ph.PIXEL_AREA_CM2 / 1000.0

    goods_mask = np.isin(pred_int, GOODS_CLASSES)
    cargo_mask = goods_mask | (pred_int == CONCEALMENT_CLASS)
    area, mass, area_px = {}, {}, {}
    total_area = max(1, int(goods_mask.sum()))
    total_mass = float(mass_map[goods_mask].sum()) or 1.0
    for k, cat in enumerate(CATEGORY_KEYS):
        m = pred_int == (2 + k)
        if m.any():
            area[cat] = round(float(m.sum() / total_area), 4)
            area_px[cat] = int(m.sum())
            mass[cat] = round(float(mass_map[m].sum() / total_mass), 4)
    confidence = float(probs_int.max(0)[cargo_mask].mean()) if cargo_mask.any() else 0.0

    # Concealment regions: connected blobs of high concealment probability.
    pc = probs_int[CONCEALMENT_CLASS]
    lab, n = ndimage.label(pc > CONCEAL_PROB)
    regions = []
    for i, sl_obj in enumerate(ndimage.find_objects(lab), start=1):
        blob = lab[sl_obj] == i
        a = int(blob.sum())
        if a < CONCEAL_MIN_AREA:
            continue
        p = pc[sl_obj][blob]
        regions.append({
            "bbox": [int(sl_obj[0].start + ph.INT_TOP), int(sl_obj[0].stop + ph.INT_TOP),
                     int(sl_obj[1].start + ph.INT_LEFT), int(sl_obj[1].stop + ph.INT_LEFT)],
            "area_px": a, "area_m2": round(a * ph.PIXEL_AREA_CM2 / 1e4, 3),
            "mean_prob": round(float(p.mean()), 3), "max_prob": round(float(p.max()), 3),
            "mass_kg": round(float(mass_map[sl_obj][blob].sum())),
        })
    regions.sort(key=lambda r: -r["max_prob"] * r["area_px"])
    smooth = ndimage.uniform_filter(pc, size=3)

    return {
        "composition_by_area": area,
        "composition_by_mass": mass,
        "category_area_px": area_px,
        "category_mass_kg": {c: round(float(mass_map[pred_int == 2 + k].sum()))
                             for k, c in enumerate(CATEGORY_KEYS) if c in area_px},
        "sections": _sections(pred_int, probs_int, mass_map),
        "goods_confidence": round(confidence, 3),
        "cargo_area_fraction": round(float(cargo_mask.mean()), 4),
        "concealment": {
            "regions": regions,
            "max_prob": round(float(smooth.max()), 4),
            "area_px": int((pc > CONCEAL_PROB).sum()),
        },
    }


def heatmaps(probs: np.ndarray) -> dict[str, np.ndarray]:
    """Images for the UI overlays (uint8, full scan size)."""
    return {
        "concealment": (probs[CONCEALMENT_CLASS] * 255).astype(np.uint8),
        "classes": probs.argmax(0).astype(np.uint8),
    }
