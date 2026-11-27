"""Loading scans for the U-Net."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

from ..synth import physics as ph
from .unet import mask_to_classes

LOG_I0 = float(np.log(ph.I0))


def scan_to_input(t: np.ndarray) -> np.ndarray:
    """Model input: log-attenuation scaled to [0, 1] (0 = empty, 1 = saturated). Linear in mass."""
    return (-np.log(np.clip(t, ph.T_FLOOR, 1.0)) / LOG_I0).astype(np.float32)


def load_records(data_dir: Path, split: str | None = None) -> list[dict]:
    recs = [json.loads(line) for line in open(Path(data_dir) / "shipments.jsonl", encoding="utf-8")]
    return [r for r in recs if split is None or r["split"] == split]


class ScanDataset(Dataset):
    """Keeps all scans in RAM as uint16 (about 130 KB each) for fast epochs."""

    def __init__(self, data_dir: Path, records: list[dict], augment: bool = False):
        self.augment = augment
        self.images = np.stack([np.asarray(Image.open(Path(data_dir) / r["scan"]["image"])) for r in records])
        self.masks = np.stack([mask_to_classes(np.asarray(Image.open(Path(data_dir) / r["scan"]["mask"])))
                               .astype(np.uint8) for r in records])
        self.rng = np.random.default_rng(0)

    def __len__(self):
        return len(self.images)

    def __getitem__(self, i):
        x = scan_to_input(ph.uint16_to_transmission(self.images[i]))
        y = self.masks[i].astype(np.int64)
        if self.augment:
            # Simulate calibration drift and extra detector noise; flip along the container length
            # (the model must recognise goods regardless of which end they sit at).
            x = x * self.rng.uniform(0.94, 1.06) + self.rng.normal(0, 0.004, x.shape).astype(np.float32)
            if self.rng.random() < 0.5:
                x, y = x[:, ::-1], y[:, ::-1]
        return torch.from_numpy(np.ascontiguousarray(x))[None], torch.from_numpy(np.ascontiguousarray(y))
