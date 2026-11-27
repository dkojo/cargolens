"""Per-category cargo renderers.

Each renderer fills a (h, w) canvas of areal density (g/cm^2, summed across the container
width) for one *section* of cargo, standing on the container floor (the bottom row of the
canvas). It returns the canvas and the number of packages it drew. The package count matters
because declarations state a package count, so the image and the paperwork can be compared
on that axis too.

The visual signatures are simplified but physically motivated:
  textiles     - compressed bales: medium, soft, fibrous, with strapping bands
  electronics  - light cartons, each holding the same small dense components (repeating pattern)
  machinery    - wooden crates with sparse, very dense metal parts (with bores and shafts)
  liquids      - drums (darker in the middle: longer chord through a cylinder) with a fill line, or IBC totes
  foodstuffs   - bags in brick pattern, pillow-shaped profile, granular
  furniture    - mostly air, thin dense frame members, soft cushions
  ceramics     - low, very heavy pallet stacks with horizontal striations
  tobacco      - extremely regular master cases with uniform medium density
"""

from __future__ import annotations

from typing import Callable

import numpy as np
from PIL import Image

Render = tuple[np.ndarray, int]


def smooth_noise(rng: np.random.Generator, h: int, w: int, cell: int = 8) -> np.ndarray:
    """Zero-mean, unit-variance low-frequency noise (bilinear-upsampled random grid)."""
    gh, gw = max(2, h // cell + 2), max(2, w // cell + 2)
    grid = rng.standard_normal((gh, gw)).astype(np.float32)
    up = np.asarray(Image.fromarray(grid).resize((w, h), Image.BILINEAR), dtype=np.float32)
    return (up - up.mean()) / (up.std() + 1e-6)


def _box(d: np.ndarray, y0: int, y1: int, x0: int, x1: int, val) -> None:
    """Add `val` (scalar or matching array) to a clipped rectangle."""
    h, w = d.shape
    ya, yb, xa, xb = max(0, y0), min(h, y1), max(0, x0), min(w, x1)
    if ya >= yb or xa >= xb:
        return
    if np.isscalar(val):
        d[ya:yb, xa:xb] += val
    else:
        d[ya:yb, xa:xb] += val[ya - y0:yb - y0, xa - x0:xb - x0]


def _pallet(d: np.ndarray, x0: int, x1: int, height: int = 4, density: float = 14.0) -> None:
    """Wooden pallet on the floor: deck boards plus three blocks."""
    h = d.shape[0]
    _box(d, h - height, h, x0, x1, density * 0.5)
    for bx in (x0, (x0 + x1) // 2 - 2, x1 - 4):
        _box(d, h - height, h, bx, bx + 4, density)


def render_textiles(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    bw, bh = int(rng.integers(34, 46)), int(rng.integers(24, 32))
    top = h - int(h * rng.uniform(0.72, 0.98))
    base = rng.uniform(48, 68)
    fib = smooth_noise(rng, h, w, 5)
    units, x = 0, 0
    while x + bw // 2 <= w:
        xe = min(x + bw, w)
        y = h
        while y - bh >= top:
            ys = y - bh
            val = base * rng.uniform(0.85, 1.15)
            _box(d, ys + 1, y - 1, x + 1, xe - 1, val * (1.0 + 0.18 * fib[ys + 1:y - 1, x + 1:xe - 1]))
            for sx in (x + bw // 3, x + 2 * bw // 3):        # strapping bands
                if sx < xe - 1:
                    _box(d, ys + 1, y - 1, sx, sx + 1, 9.0)
            units += 1
            y = ys
        x = xe
    return np.clip(d, 0, None), units


def render_electronics(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    cw, ch = int(rng.integers(20, 26)), int(rng.integers(16, 22))
    shell, fill = rng.uniform(8, 12), rng.uniform(12, 20)
    # One product per shipment: every carton contains the same component layout.
    comps = []
    for _ in range(int(rng.integers(2, 6))):
        ph, pw = int(rng.integers(2, 6)), int(rng.integers(3, 10))
        comps.append((int(rng.integers(2, max(3, ch - ph - 1))), int(rng.integers(2, max(3, cw - pw - 1))),
                      ph, pw, rng.uniform(45, 90)))
    top = h - int(h * rng.uniform(0.7, 0.95))
    units, px = 0, 0
    while px + 24 <= w:
        pxe = min(px + 48, w)
        _pallet(d, px, pxe)
        for cx in range(px, pxe - cw // 2, cw):
            y = h - 4
            while y - ch >= top:
                ys = y - ch
                _box(d, ys, y, cx, cx + cw, fill)
                _box(d, ys, ys + 1, cx, cx + cw, shell)
                _box(d, ys, y, cx, cx + 1, shell)
                for (oy, ox, ph, pw, pd) in comps:
                    jy, jx = int(rng.integers(-1, 2)), int(rng.integers(-1, 2))
                    _box(d, ys + oy + jy, ys + oy + jy + ph, cx + ox + jx, cx + ox + jx + pw, pd)
                units += 1
                y = ys
        px = pxe + 1
    return np.clip(d, 0, None), units


def render_machinery(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    units, x = 0, int(rng.integers(0, 6))
    while x + 40 <= w:
        cw = int(min(rng.integers(50, 130), w - x))
        chh = int(h * rng.uniform(0.4, 0.9))
        y0 = h - chh
        # Crate: timber frame plus a diagonal brace.
        _box(d, y0, h, x, x + cw, 1.5)
        for (a, b, c, e) in ((y0, y0 + 2, x, x + cw), (h - 3, h, x, x + cw), (y0, h, x, x + 2), (y0, h, x + cw - 2, x + cw)):
            _box(d, a, b, c, e, 9.0)
        brace = (np.abs((yy - y0) * cw - (xx - x) * chh) < 1.2 * max(cw, chh)) & (yy >= y0) & (xx >= x) & (xx < x + cw)
        d[brace] += 5.0
        # 1-3 dense metal parts inside the crate.
        for _ in range(int(rng.integers(1, 4))):
            pw, ph = int(rng.integers(12, max(13, cw - 8))), int(rng.integers(10, max(11, chh - 8)))
            px0 = x + int(rng.integers(3, max(4, cw - pw - 2)))
            py0 = h - 3 - ph - int(rng.integers(0, max(1, chh - ph - 6)))
            cy, cx = py0 + ph / 2, px0 + pw / 2
            dens = rng.uniform(90, 230)
            if rng.random() < 0.55:      # housing (e.g. a pump body): filled ellipse with a central bore
                r = ((yy - cy) / (ph / 2)) ** 2 + ((xx - cx) / (pw / 2)) ** 2
                part = np.where(r <= 1.0, dens * np.sqrt(np.clip(1 - r, 0, 1)) + dens * 0.3, 0.0)
                bore = ((yy - cy) ** 2 + (xx - cx) ** 2) < (min(pw, ph) * 0.18) ** 2
                part[bore] *= 0.25
            else:                        # horizontal shaft or gear block: cylinder chord profile vertically
                inside = (yy >= py0) & (yy < py0 + ph) & (xx >= px0) & (xx < px0 + pw)
                chord = np.sqrt(np.clip(1 - ((yy - cy) / (ph / 2)) ** 2, 0, 1))
                part = np.where(inside, dens * (0.35 + 0.65 * chord), 0.0)
            d += part.astype(np.float32)
        units += 1
        x += cw + int(rng.integers(2, 12))
    return np.clip(d, 0, None), units


def render_liquids(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    units = 0
    if rng.random() < 0.7:               # 200 L steel drums (diameter ~58 cm ~ 23 px, height ~88 cm ~ 36 px)
        dia, dh = 23, 36
        tiers = 2 if rng.random() < 0.6 else 1
        center = rng.uniform(120, 175)  # path at the drum axis summed over the drums across the width
        cols = np.arange(dia) - (dia - 1) / 2
        chord = np.sqrt(np.clip(1 - (cols / (dia / 2)) ** 2, 0, 1)).astype(np.float32)
        x = 0
        while x + dia <= w:
            for t in range(tiers):
                yb = h - 4 - t * (dh + 4)
                yt = yb - dh
                if yt < 0:
                    break
                fill_row = yt + int(dh * (1 - rng.uniform(0.85, 0.96)))
                liquid = np.outer(np.ones(yb - fill_row, np.float32), chord * center)
                _box(d, fill_row, yb, x, x + dia, liquid)
                _box(d, yt, yb, x, x + dia, np.outer(np.ones(dh, np.float32), 4.0 + 30.0 * (chord < 0.35)))  # steel shell
                _box(d, yt, yt + 1, x, x + dia, 25.0)          # lid and chime rings
                _box(d, yt + dh // 3, yt + dh // 3 + 1, x, x + dia, 12.0)
                _box(d, yt + 2 * dh // 3, yt + 2 * dh // 3 + 1, x, x + dia, 12.0)
                _box(d, yb, yb + 4, x, x + dia, 10.0)            # pallet under each tier
                units += 1
            x += dia + 1
    else:                                 # 1000 L IBC totes: cube in a steel cage on a pallet
        iw, ih = 42, 46
        x = 0
        while x + iw <= w:
            yb = h - 5
            yt = yb - ih
            fill_row = yt + int(ih * (1 - rng.uniform(0.85, 0.97)))
            _box(d, fill_row, yb, x + 1, x + iw - 1, rng.uniform(80, 110))
            for gx in range(x, x + iw, 8):
                _box(d, yt, yb, gx, gx + 1, 6.0)
            for gy in range(yt, yb, 8):
                _box(d, gy, gy + 1, x, x + iw, 6.0)
            _box(d, yb, h, x, x + iw, 22.0)
            units += 1
            x += iw + 2
    return np.clip(d, 0, None), units


def render_foodstuffs(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    bw, bh = int(rng.integers(28, 34)), int(rng.integers(9, 12))
    peak = rng.uniform(90, 125)
    top = h - int(h * rng.uniform(0.82, 0.97))
    r = np.arange(bh) - (bh - 1) / 2
    profile = np.sqrt(np.clip(1 - (r / (bh / 2 + 0.6)) ** 2, 0, 1)).astype(np.float32)
    units, row, y = 0, 0, h
    while y - bh >= top:
        ys = y - bh
        offset = (bw // 2) * (row % 2)
        for x in range(-offset, w, bw):
            prof = np.outer(profile, np.ones(bw, np.float32))
            edge = np.ones(bw, np.float32)
            edge[:2] = edge[-2:] = 0.7
            grain = 1.0 + 0.07 * rng.standard_normal((bh, bw)).astype(np.float32)
            _box(d, ys, y, x, x + bw, peak * rng.uniform(0.92, 1.08) * prof * edge * grain)
            if 0 <= x + bw // 2 < w:      # count a bag if its centre lies inside this section
                units += 1
        y = ys
        row += 1
    return np.clip(d, 0, None), units


def render_furniture(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    units, x = 0, int(rng.integers(0, 5))
    frame = rng.uniform(80, 120)
    while x + 30 <= w:
        iw = int(min(rng.integers(40, 100), w - x))
        stack_y = h
        for _ in range(int(rng.integers(1, 3))):
            ih = int(rng.integers(26, 48))
            yt = stack_y - ih
            if yt < 0:
                break
            kind = rng.integers(0, 3)
            _box(d, yt, yt + 2, x, x + iw, frame)                 # top rail
            _box(d, stack_y - 2, stack_y, x, x + iw, frame)       # bottom rail
            _box(d, yt, stack_y, x, x + 2, frame)                 # sides
            _box(d, yt, stack_y, x + iw - 2, x + iw, frame)
            if kind == 0:                                          # upholstered seat: soft cushions
                _box(d, yt + 4, stack_y - 3, x + 3, x + iw - 3, rng.uniform(16, 26) * (1 + 0.2 * smooth_noise(rng, stack_y - 3 - yt - 4, iw - 6, 6)))
            elif kind == 1:                                        # cabinet: shelves
                for sy in range(yt + 10, stack_y - 4, 10):
                    _box(d, sy, sy + 2, x + 2, x + iw - 2, frame * 0.7)
                _box(d, yt + 2, stack_y - 2, x + 2, x + iw - 2, 9.0)
            else:                                                  # table: top and legs only
                for lx in (x + 4, x + iw - 7):
                    _box(d, yt + 2, stack_y - 2, lx, lx + 3, frame * 0.8)
            units += 1
            stack_y = yt - 1
        x += iw + int(rng.integers(2, 10))
    return np.clip(d, 0, None), units


def render_ceramics(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    base = rng.uniform(135, 195)
    box_h = int(rng.integers(4, 6))
    units, x = 0, 0
    while x + 30 <= w:
        xe = min(x + 46, w)
        sh = int(rng.integers(30, 52))
        _pallet(d, x, xe, height=5, density=16.0)
        yb = h - 5
        rows = np.arange(sh)
        stri = np.where(rows % box_h == 0, 0.78, 1.0).astype(np.float32)
        val = base * rng.uniform(0.93, 1.07) * np.outer(stri, np.ones(xe - x - 2, np.float32))
        _box(d, yb - sh, yb, x + 1, xe - 1, val)
        units += 1
        x = xe + 2
    return np.clip(d, 0, None), units


def render_tobacco(rng: np.random.Generator, h: int, w: int) -> Render:
    d = np.zeros((h, w), np.float32)
    cw, ch = 24, 16
    base = rng.uniform(50, 64)
    top = h - int(h * rng.uniform(0.78, 0.92))
    units, px = 0, 0
    while px + 48 <= w:
        _pallet(d, px, px + 48)
        for cx in (px, px + cw):
            y = h - 4
            while y - ch >= top:
                ys = y - ch
                body = base * (1 + 0.03 * rng.standard_normal((ch, cw)).astype(np.float32))
                body[0, :] *= 0.85
                body[:, 0] *= 0.85
                _box(d, ys, y, cx, cx + cw, body)
                units += 1
                y = ys
        px += 49
    return np.clip(d, 0, None), units


def render_personal_effects(rng: np.random.Generator, h: int, w: int) -> Render:
    """A household move: the opposite of a commercial load. Nothing repeats.

    Mixed carton sizes with assorted contents, an appliance or two (dense motor at the base),
    odd furniture and rolled items such as carpets. The key visual cue that a commercial
    consignment is hiding inside is a block of IDENTICAL packages, which this renderer never produces.
    """
    d = np.zeros((h, w), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    units, x = 0, int(rng.integers(0, 4))
    while x + 18 <= w:
        kind = rng.choice(["boxes", "appliance", "furniture", "roll"], p=[0.55, 0.15, 0.2, 0.1])
        if kind == "boxes":
            bw = int(min(rng.integers(18, 40), w - x))
            y = h
            for _ in range(int(rng.integers(1, 5))):
                bh = int(rng.integers(12, 30))
                if y - bh < 4:
                    break
                ys = y - bh
                _box(d, ys, y, x, x + bw, rng.uniform(3, 18))
                _box(d, ys, ys + 1, x, x + bw, 6.0)
                for _ in range(int(rng.integers(1, 5))):          # assorted contents: books, kitchenware, shoes...
                    ow, oh = int(rng.integers(3, max(4, bw - 4))), int(rng.integers(2, max(3, bh - 3)))
                    ox, oy = x + int(rng.integers(1, max(2, bw - ow))), ys + int(rng.integers(1, max(2, bh - oh)))
                    _box(d, oy, oy + oh, ox, ox + ow, rng.uniform(8, 55))
                units += 1
                y = ys - int(rng.integers(0, 2))
        elif kind == "appliance":                                  # washing machine / fridge
            bw = int(min(rng.integers(24, 34), w - x))
            bh = int(rng.integers(40, 70))
            ys = h - bh
            _box(d, ys, h, x, x + bw, 3.0)
            for (a, b, c, e) in ((ys, ys + 2, x, x + bw), (ys, h, x, x + 2), (ys, h, x + bw - 2, x + bw)):
                _box(d, a, b, c, e, 25.0)
            _box(d, h - 12, h - 2, x + 4, x + bw - 4, rng.uniform(80, 140))   # motor / compressor
            if rng.random() < 0.5:                                 # drum
                cy, cx, r = ys + bh * 0.45, x + bw / 2, bw * 0.32
                ring = np.abs(np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2) - r) < 1.2
                d[ring] += 30.0
            units += 1
        elif kind == "furniture":
            bw = int(min(rng.integers(30, 70), w - x))
            bh = int(rng.integers(25, 55))
            ys = h - bh
            fr = rng.uniform(40, 90)
            for (a, b, c, e) in ((ys, ys + 2, x, x + bw), (h - 2, h, x, x + bw), (ys, h, x, x + 2), (ys, h, x + bw - 2, x + bw)):
                _box(d, a, b, c, e, fr)
            _box(d, ys + 3, h - 3, x + 3, x + bw - 3, rng.uniform(2, 14))
            units += 1
        else:                                                      # rolled carpet / mattress lying flat
            bw = int(min(rng.integers(40, 90), w - x))
            bh = int(rng.integers(10, 18))
            r = np.arange(bh) - (bh - 1) / 2
            prof = np.sqrt(np.clip(1 - (r / (bh / 2)) ** 2, 0, 1)).astype(np.float32)
            _box(d, h - bh, h, x, x + bw, np.outer(prof, np.ones(bw, np.float32)) * rng.uniform(30, 60))
            units += 1
        x += bw + int(rng.integers(1, 7))
    return np.clip(d, 0, None), units


RENDERERS: dict[str, Callable[[np.random.Generator, int, int], Render]] = {
    "personal_effects": render_personal_effects,
    "textiles": render_textiles,
    "electronics": render_electronics,
    "machinery": render_machinery,
    "liquids": render_liquids,
    "foodstuffs": render_foodstuffs,
    "furniture": render_furniture,
    "ceramics": render_ceramics,
    "tobacco": render_tobacco,
}
