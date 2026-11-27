"""Render the image layers the scan viewer stacks: scan, goods map, concealment heatmap.

Layers are RGBA PNGs at 2x scan resolution with transparent backgrounds, so the browser can
toggle and fade each one independently over the scan.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from ..catalog import CATEGORIES, CATEGORY_KEYS
from ..synth.preview import display_image
from ..vision.unet import CONCEALMENT_CLASS

SCALE = 2


def _hex(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _up(img: Image.Image, smooth: bool) -> Image.Image:
    return img.resize((img.width * SCALE, img.height * SCALE), Image.BILINEAR if smooth else Image.NEAREST)


def render_layers(t: np.ndarray, probs: np.ndarray, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    _up(Image.fromarray(display_image(t)), smooth=True).save(out_dir / "scan.png", optimize=True)

    pred = probs.argmax(0)
    rgba = np.zeros(pred.shape + (4,), np.uint8)
    for k, cat in enumerate(CATEGORY_KEYS):
        m = pred == 2 + k
        rgba[m, :3] = _hex(CATEGORIES[cat].color)
        rgba[m, 3] = 150
    # Concealment: reserved status-critical red WITH a diagonal hatch, so it is never confused
    # with a goods colour (texture is the secondary encoding).
    m = pred == CONCEALMENT_CLASS
    yy, xx = np.indices(pred.shape)
    stripe = ((xx + yy) % 4) < 2
    rgba[m & stripe] = (208, 59, 59, 235)
    rgba[m & ~stripe] = (255, 255, 255, 120)
    _up(Image.fromarray(rgba, "RGBA"), smooth=False).save(out_dir / "goods.png", optimize=True)

    p = probs[CONCEALMENT_CLASS]
    heat = np.zeros(p.shape + (4,), np.uint8)
    # One hue (status critical) whose opacity encodes probability: a sequential scale, not a rainbow.
    heat[..., 0], heat[..., 1], heat[..., 2] = 208, 59, 59
    heat[..., 3] = (np.clip(p * 1.25, 0, 1) * 235).astype(np.uint8)
    _up(Image.fromarray(heat, "RGBA"), smooth=True).save(out_dir / "heat.png", optimize=True)
