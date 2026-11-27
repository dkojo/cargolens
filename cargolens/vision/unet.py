"""A compact U-Net for per-pixel classification of cargo scans.

Why segmentation rather than a whole-image classifier (DECISIONS D-011): a segmentation
model's output is itself spatial evidence. It says *where* it sees electronics or a
concealed object, so the explanation is the prediction, not a post-hoc saliency map.

Size: about 1.9 M parameters, so it trains in minutes on a 4 GB laptop GPU (GTX 1650).
"""

from __future__ import annotations

import torch
from torch import nn

from ..catalog import CATEGORY_KEYS

# Contiguous class indices used by the model.
CLASS_NAMES: list[str] = ["air", "container"] + list(CATEGORY_KEYS) + ["concealment"]
N_CLASSES = len(CLASS_NAMES)                 # 11
GOODS_CLASSES = list(range(2, 2 + len(CATEGORY_KEYS)))
CONCEALMENT_CLASS = N_CLASSES - 1


def mask_to_classes(mask):
    """Map the generator's label values (0, 1, 10+k, 200) to contiguous classes 0..10."""
    import numpy as np
    out = np.zeros(mask.shape, np.int64)
    out[mask == 1] = 1
    for k in range(len(CATEGORY_KEYS)):
        out[mask == 10 + k] = 2 + k
    out[mask == 200] = CONCEALMENT_CLASS
    return out


class _Block(nn.Module):
    def __init__(self, cin: int, cout: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
            nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        )

    def forward(self, x):
        return self.net(x)


class UNet(nn.Module):
    def __init__(self, in_ch: int = 1, n_classes: int = N_CLASSES, base: int = 16):
        super().__init__()
        c = [base, base * 2, base * 4, base * 8, base * 16]
        self.enc = nn.ModuleList([_Block(in_ch, c[0]), _Block(c[0], c[1]), _Block(c[1], c[2]), _Block(c[2], c[3])])
        self.pool = nn.MaxPool2d(2)
        self.mid = _Block(c[3], c[4])
        self.up = nn.ModuleList([nn.ConvTranspose2d(c[i + 1], c[i], 2, stride=2) for i in reversed(range(4))])
        self.dec = nn.ModuleList([_Block(c[i] * 2, c[i]) for i in reversed(range(4))])
        self.head = nn.Conv2d(c[0], n_classes, 1)

    def forward(self, x):
        skips = []
        for enc in self.enc:
            x = enc(x)
            skips.append(x)
            x = self.pool(x)
        x = self.mid(x)
        for up, dec, skip in zip(self.up, self.dec, reversed(skips)):
            x = dec(torch.cat([up(x), skip], dim=1))
        return self.head(x)
