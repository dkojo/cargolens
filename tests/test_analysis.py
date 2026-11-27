"""Tests for the explainable analysis layer (declaration parser, weight check, mismatch engine).

The scan model is replaced by an *oracle* built from the ground-truth masks. This isolates the
rules: if the engine is handed a perfect segmentation, it must raise the right flag for each
irregularity type and stay quiet on clean loads.
"""

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cargolens.analysis.declaration import parse_declaration
from cargolens.pipeline import analyze
from cargolens.risk.features import FEATURE_NAMES
from cargolens.synth import physics as ph
from cargolens.synth.generate import SynthConfig, generate
from cargolens.vision.unet import N_CLASSES, mask_to_classes


@pytest.fixture(scope="module")
def analysed(tmp_path_factory):
    out = tmp_path_factory.mktemp("synth")
    generate(SynthConfig(n_shipments=250, seed=3), out, verbose=False)
    res = []
    for line in open(out / "shipments.jsonl", encoding="utf-8"):
        r = json.loads(line)
        t = ph.uint16_to_transmission(np.asarray(Image.open(out / r["scan"]["image"])))
        cls = mask_to_classes(np.asarray(Image.open(out / r["scan"]["mask"])))
        probs = np.eye(N_CLASSES, dtype=np.float32)[cls].transpose(2, 0, 1)     # oracle one-hot
        model_view = {k: r[k] for k in ("shipment_id", "declaration", "shipper", "consignee")}
        res.append((r["ground_truth"], analyze(model_view, t, probs)))
    return res


def _codes(a):
    return {f["code"] for f in a["flags"]}


def _rate(analysed, kind, codes):
    sub = [a for gt, a in analysed if gt["irregularity_type"] == kind]
    assert sub, f"no {kind} in fixture"
    return np.mean([bool(_codes(a) & codes) for a in sub])


def test_misdeclared_goods_flagged(analysed):
    assert _rate(analysed, "misdeclared_goods", {"GOODS_MISMATCH"}) > 0.9


def test_concealment_flagged(analysed):
    assert _rate(analysed, "concealment", {"CONCEALMENT_SUSPECTED"}) > 0.9


def test_underdeclared_weight_flagged(analysed):
    assert _rate(analysed, "underdeclared_weight", {"WEIGHT_EXCESS"}) > 0.7


def test_undeclared_items_flagged(analysed):
    assert _rate(analysed, "undeclared_items", {"UNDECLARED_GOODS"}) > 0.8


def test_clean_loads_rarely_get_high_flags(analysed):
    clean = [a for gt, a in analysed if gt["irregularity_type"] == "clean"]
    high = np.mean([any(f["severity"] == "high" for f in a["flags"]) for a in clean])
    assert high < 0.05


def test_every_flag_is_explained(analysed):
    for _, a in analysed:
        for f in a["flags"]:
            assert f["explanation"] and f["title"] and f["source"] in ("physics", "rules", "ml")
            if f["code"] in ("CONCEALMENT_SUSPECTED", "GOODS_MISMATCH", "UNDECLARED_GOODS"):
                assert f["regions"], f"{f['code']} must point at image regions"


def test_feature_vector_complete(analysed):
    for _, a in analysed:
        assert list(a["features"]) == FEATURE_NAMES
        assert all(np.isfinite(v) for v in a["features"].values())


def test_value_low_rule():
    decl = {"items": [{"line": 1, "hs_code": "8517.13", "description": "Smartphones", "packages": 10,
                       "package_type": "carton", "gross_weight_kg": 1000.0, "customs_value_usd": 5000.0}],
            "total_gross_weight_kg": 1000.0, "total_packages": 10}
    out = parse_declaration(decl)
    assert out["declared_categories"] == ["electronics"]
    assert any(f.code == "VALUE_LOW" for f in out["flags"])     # $5/kg vs typical $25-80/kg
