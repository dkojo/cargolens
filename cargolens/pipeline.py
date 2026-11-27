"""End-to-end analysis of one shipment: declaration + scan -> evidence, flags and risk features.

This module is the single entry point the API (Phase 3) will call. It never reads `ground_truth`.
"""

from __future__ import annotations

import numpy as np

from .analysis.declaration import parse_declaration
from .analysis.mismatch import compare
from .analysis.weight import weight_check
from .risk.features import build_features
from .vision.infer import summarize


def analyze(record: dict, t: np.ndarray, probs: np.ndarray) -> dict:
    """`record` needs `declaration`, `shipper` and `consignee`; `probs` is the scan model output for `t`."""
    decl = parse_declaration(record["declaration"], record["shipper"], record.get("consignee"))
    weight = weight_check(t, decl["declared_weight_kg"])
    scan = summarize(probs, t)
    mm = compare(decl, weight, scan)
    return {
        "shipment_id": record.get("shipment_id"),
        "declaration": {k: v for k, v in decl.items() if k != "flags"},
        "weight": {k: v for k, v in weight.items() if k != "flags"},
        "scan": scan,
        "flags": mm["flags"],
        "mismatch_summary": mm["summary"],
        "features": build_features(record, decl, weight, scan, mm),
    }
