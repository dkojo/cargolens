"""Concealment anomalies planted inside otherwise legitimate loads.

The three kinds reflect concealment patterns that examiners commonly describe:
  dense_block      - a compact, much denser object than the surrounding goods (e.g. metal
                     items such as weapons or parts hidden in textiles or furniture)
  organic_packets  - a tidy cluster of small, uniform bricks (e.g. narcotics or currency
                     bundles) tucked among the goods, often low down or near the doors
  false_wall       - a fabricated compartment at the nose (front) of the container, giving a
                     uniform extra band of material where only the front wall should be

Each function edits the interior density canvas in place and returns a bounding box in
INTERIOR coordinates (y0, y1, x0, x1). The generator converts these to full-image coordinates
and stores them as ground truth, so later we can measure whether the model's heatmap points
at the right place, not only whether it raised the right flag.
"""

from __future__ import annotations

import numpy as np

from .textures import smooth_noise

BBox = tuple[int, int, int, int]


def _occupied_point(rng: np.random.Generator, d: np.ndarray, x_max: int) -> tuple[int, int]:
    """Pick a random point inside the cargo (not in empty air), so the anomaly is hidden among goods."""
    ys, xs = np.nonzero(d[:, :x_max] > 3.0)
    if len(ys) == 0:
        return d.shape[0] - 10, max(10, x_max // 2)
    i = int(rng.integers(0, len(ys)))
    return int(ys[i]), int(xs[i])


def add_dense_block(rng: np.random.Generator, d: np.ndarray, cargo_end: int, strength: float = 1.0, size: float = 1.0) -> BBox:
    h, _ = d.shape
    bh, bw = max(4, int(rng.integers(8, 22) * size)), max(5, int(rng.integers(10, 30) * size))
    cy, cx = _occupied_point(rng, d, cargo_end)
    y0 = int(np.clip(cy - bh // 2, 2, h - bh - 2))
    x0 = int(np.clip(cx - bw // 2, 2, max(3, cargo_end - bw - 2)))
    dens = rng.uniform(70, 150) * strength
    block = dens * (1.0 + 0.1 * smooth_noise(rng, bh, bw, 4))
    # Rounded corners so it does not look like a perfect synthetic rectangle.
    block[0, 0] = block[0, -1] = block[-1, 0] = block[-1, -1] = 0
    d[y0:y0 + bh, x0:x0 + bw] += block
    return (y0, y0 + bh, x0, x0 + bw)


def add_organic_packets(rng: np.random.Generator, d: np.ndarray, cargo_end: int, strength: float = 1.0, size: float = 1.0) -> BBox:
    h, _ = d.shape
    pw, ph = int(rng.integers(5, 8)), int(rng.integers(3, 5))
    nc, nr = max(1, int(rng.integers(2, 6) * size)), max(1, int(rng.integers(2, 6) * size))
    cw_, ch_ = nc * (pw + 1), nr * (ph + 1)
    # Bias towards the floor and the door end, where examiners often find rip-on/rip-off loads.
    if rng.random() < 0.5:
        y0 = h - ch_ - int(rng.integers(4, 12))
    else:
        cy, _ = _occupied_point(rng, d, cargo_end)
        y0 = int(np.clip(cy - ch_ // 2, 2, h - ch_ - 2))
    if rng.random() < 0.4:
        x0 = max(2, cargo_end - cw_ - int(rng.integers(2, 20)))
    else:
        _, cx = _occupied_point(rng, d, cargo_end)
        x0 = int(np.clip(cx - cw_ // 2, 2, max(3, cargo_end - cw_ - 2)))
    dens = rng.uniform(18, 35) * strength
    for i in range(nr):
        for j in range(nc):
            yy, xx = y0 + i * (ph + 1), x0 + j * (pw + 1)
            d[yy:yy + ph, xx:xx + pw] += dens * rng.uniform(0.95, 1.05)
    return (y0, y0 + ch_, x0, x0 + cw_)


def add_false_wall(rng: np.random.Generator, d: np.ndarray, wall_w: int, strength: float = 1.0) -> BBox:
    """Fill the first `wall_w` columns (the nose) with a uniform hidden compartment.

    The generator reserves this space by starting the legitimate cargo after the wall.
    """
    h, _ = d.shape
    top = int(rng.integers(2, 10))
    dens = rng.uniform(25, 50) * strength
    band = dens * (1.0 + 0.05 * smooth_noise(rng, h - top, wall_w, 3))
    d[top:, :wall_w] += band
    d[top:, wall_w - 1:wall_w] += 20.0 * strength           # the fabricated panel itself
    return (top, h, 0, wall_w)


CONCEALMENT_KINDS = {"dense_block": 0.35, "organic_packets": 0.45, "false_wall": 0.20}
