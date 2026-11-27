"""Train the scan segmentation model.

    python -m cargolens.vision.train --name full          # all training scans -> deployed model
    python -m cargolens.vision.train --name foldA --fold A # half of the training scans (cross-fitting)
    python -m cargolens.vision.train --name foldB --fold B

Cross-fitting (DECISIONS D-012): the risk ranker is trained on scan-model outputs. If those
outputs came from a model that had already seen the same scans, they would look better than
real-world outputs, and the ranker would learn to over-trust them. Fold A predicts fold B's
scans and vice versa, so every training shipment gets an honest, out-of-sample prediction.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, WeightedRandomSampler

from .data import ScanDataset, load_records
from .unet import CLASS_NAMES, CONCEALMENT_CLASS, GOODS_CLASSES, N_CLASSES, UNet

# Mixed precision is OFF: GTX 16xx cards produce NaN losses (and run slower) in fp16.
# Turn it on for RTX-class or cloud GPUs.
USE_AMP = False
CONC_OVERSAMPLE = 4.0
FAIL_FAST_EPOCH = 6     # stop if concealment is still never predicted by this epoch


def class_weights() -> torch.Tensor:
    w = torch.ones(N_CLASSES)
    w[0] = 0.3            # air: abundant and easy
    w[1] = 0.3            # container structure: identical in every scan
    w[CONCEALMENT_CLASS] = 15.0  # rare and small, and the costliest to miss
    return w


def dice_loss(logits: torch.Tensor, target: torch.Tensor, cls: int) -> torch.Tensor:
    """Soft dice for one class, pooled over the WHOLE batch.

    Computing it per image and averaging made the model collapse: most scans contain no
    concealment, and on those a per-image dice is minimised by predicting nothing at all.
    """
    p = torch.softmax(logits.float(), 1)[:, cls]
    t = (target == cls).float()
    inter = (p * t).sum()
    return 1 - (2 * inter + 1) / (p.sum() + t.sum() + 1)


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: str) -> dict:
    model.eval()
    conf = torch.zeros(N_CLASSES, N_CLASSES, dtype=torch.int64, device=device)
    for x, y in loader:
        x, y = x.to(device), y.to(device)
        with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=USE_AMP and device == "cuda"):
            pred = model(x).argmax(1)
        idx = y.flatten() * N_CLASSES + pred.flatten()
        conf += torch.bincount(idx, minlength=N_CLASSES ** 2).reshape(N_CLASSES, N_CLASSES)
    conf = conf.cpu().numpy().astype(np.float64)
    tp = np.diag(conf)
    iou = tp / np.maximum(1, conf.sum(0) + conf.sum(1) - tp)
    recall = tp / np.maximum(1, conf.sum(1))
    precision = tp / np.maximum(1, conf.sum(0))
    goods_miou = float(np.mean(iou[GOODS_CLASSES]))
    return {
        "goods_miou": goods_miou,
        "concealment_iou": float(iou[CONCEALMENT_CLASS]),
        "concealment_pixel_recall": float(recall[CONCEALMENT_CLASS]),
        "concealment_pixel_precision": float(precision[CONCEALMENT_CLASS]),
        "per_class_iou": {CLASS_NAMES[i]: round(float(iou[i]), 4) for i in range(N_CLASSES)},
        "score": goods_miou + float(iou[CONCEALMENT_CLASS]),
    }


def train(data_dir: Path, name: str, fold: str | None, epochs: int, batch: int, lr: float, out_dir: Path) -> dict:
    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.backends.cudnn.benchmark = True
    train_recs = load_records(data_dir, "train")
    if fold == "A":
        train_recs = train_recs[0::2]
    elif fold == "B":
        train_recs = train_recs[1::2]
    val_recs = load_records(data_dir, "val")
    print(f"[{name}] device={device} train={len(train_recs)} val={len(val_recs)}")

    # Oversample scans that contain a concealment (about 6% of scans) so that most batches
    # include at least one positive example to learn from.
    has_conc = np.array([bool(r["ground_truth"]["concealment_kind"]) for r in train_recs])
    sampler = WeightedRandomSampler(np.where(has_conc, CONC_OVERSAMPLE, 1.0), num_samples=len(train_recs),
                                    replacement=True, generator=torch.Generator().manual_seed(0))
    tr = DataLoader(ScanDataset(data_dir, train_recs, augment=True), batch_size=batch, sampler=sampler,
                    num_workers=0, drop_last=True)
    va = DataLoader(ScanDataset(data_dir, val_recs), batch_size=16, shuffle=False, num_workers=0)

    model = UNet().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=epochs * len(tr), pct_start=0.15)
    ce = nn.CrossEntropyLoss(weight=class_weights().to(device))
    scaler = torch.amp.GradScaler(enabled=USE_AMP and device == "cuda")

    best, history = None, []
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"unet_{name}.pt"
    t0 = time.time()
    for ep in range(1, epochs + 1):
        model.train()
        tot = 0.0
        for x, y in tr:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=USE_AMP and device == "cuda"):
                logits = model(x)
                loss = ce(logits.float(), y) + 0.5 * dice_loss(logits, y, CONCEALMENT_CLASS)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            tot += loss.item()
        m = evaluate(model, va, device)
        history.append({"epoch": ep, "loss": tot / len(tr), **{k: v for k, v in m.items() if k != "per_class_iou"}})
        print(f"[{name}] ep {ep:2d} loss {tot / len(tr):.4f} goods mIoU {m['goods_miou']:.3f} "
              f"conceal IoU {m['concealment_iou']:.3f} (recall {m['concealment_pixel_recall']:.3f}) "
              f"{time.time() - t0:.0f}s", flush=True)
        if ep == FAIL_FAST_EPOCH and m["concealment_pixel_recall"] == 0.0:
            raise RuntimeError(f"[{name}] concealment still never predicted at epoch {ep}; stopping early")
        if best is None or m["score"] > best["score"]:
            best = {**m, "epoch": ep}
            torch.save({"state_dict": model.state_dict(), "class_names": CLASS_NAMES, "name": name,
                        "fold": fold, "train_ids": [r["shipment_id"] for r in train_recs], "val_metrics": best}, path)

    report = {"name": name, "fold": fold, "epochs": epochs, "batch": batch, "lr": lr,
              "n_train": len(train_recs), "n_val": len(val_recs), "best": best, "history": history,
              "train_seconds": round(time.time() - t0)}
    (out_dir / f"unet_{name}.json").write_text(json.dumps(report, indent=2))
    print(f"[{name}] best epoch {best['epoch']}: goods mIoU {best['goods_miou']:.3f}, conceal IoU {best['concealment_iou']:.3f} -> {path}")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v1"))
    ap.add_argument("--name", default="full")
    ap.add_argument("--fold", choices=["A", "B"], default=None)
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--out", type=Path, default=Path("models"))
    a = ap.parse_args(argv)
    train(a.data, a.name, a.fold, a.epochs, a.batch, a.lr, a.out)


if __name__ == "__main__":
    main()
