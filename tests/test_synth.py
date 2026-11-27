"""Tests for the synthetic data generator.

These check the properties the rest of the system relies on: reproducibility, physical
consistency between scan and ground truth, label integrity and the agreed prevalence.
"""

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cargolens.catalog import CATEGORY_KEYS, hs_to_category
from cargolens.synth import physics as ph
from cargolens.synth.generate import SynthConfig, generate, iso6346_check_digit
from cargolens.synth.textures import RENDERERS


@pytest.fixture(scope="module")
def dataset(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("synth")
    generate(SynthConfig(n_shipments=300, seed=7), out, verbose=False)
    return out


def _records(path: Path) -> list[dict]:
    return [json.loads(line) for line in open(path / "shipments.jsonl", encoding="utf-8")]


def test_iso6346_check_digit_known_example():
    # Standard published example: CSQU305438 has check digit 3.
    assert iso6346_check_digit("CSQU305438") == 3


def test_generated_container_ids_are_valid(dataset):
    for r in _records(dataset):
        cid = r["declaration"]["container_id"]
        assert len(cid) == 11 and iso6346_check_digit(cid[:10]) == int(cid[10])


def test_reproducible(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(SynthConfig(n_shipments=15, seed=11), a, verbose=False)
    generate(SynthConfig(n_shipments=15, seed=11), b, verbose=False)
    ra, rb = _records(a), _records(b)
    assert [r["declaration"] for r in ra] == [r["declaration"] for r in rb]
    for r in ra:
        ia = np.asarray(Image.open(a / r["scan"]["image"]))
        ib = np.asarray(Image.open(b / r["scan"]["image"]))
        assert np.array_equal(ia, ib)


def test_prevalence_near_target(dataset):
    recs = _records(dataset)
    rate = np.mean([r["ground_truth"]["is_irregular"] for r in recs])
    assert 0.12 < rate < 0.28        # target 0.20 with n=300 sampling noise


def test_every_renderer_produces_cargo():
    rng = np.random.default_rng(0)
    for cat, fn in RENDERERS.items():
        d, units = fn(rng, ph.INT_H, 300)
        assert d.shape == (ph.INT_H, 300) and (d >= 0).all()
        assert units > 0 and d.sum() > 0, cat


def test_scan_weight_estimate_tracks_truth_on_clean_loads(dataset):
    """The physics-only weight check is the backbone of the weight-mismatch flag."""
    errs = []
    for r in _records(dataset):
        gt = r["ground_truth"]
        if gt["irregularity_type"] != "clean":
            continue
        t = ph.uint16_to_transmission(np.asarray(Image.open(dataset / r["scan"]["image"])))
        est = ph.estimate_cargo_mass_kg(t)
        errs.append((est["mass_kg"] - gt["true_mass_kg"]) / gt["true_mass_kg"])
    errs = np.array(errs)
    assert abs(np.median(errs)) < 0.05
    assert np.mean(np.abs(errs) < 0.15) > 0.9


def test_underdeclared_weight_is_visible_to_physics(dataset):
    for r in _records(dataset):
        gt = r["ground_truth"]
        if gt["irregularity_type"] == "underdeclared_weight":
            declared = r["declaration"]["total_gross_weight_kg"]
            assert declared < gt["true_mass_kg"] * 0.95


def test_masks_and_bboxes_consistent(dataset):
    for r in _records(dataset):
        mask = np.asarray(Image.open(dataset / r["scan"]["mask"]))
        gt = r["ground_truth"]
        assert mask.shape == (ph.IMG_H, ph.IMG_W)
        if gt["concealment_kind"]:
            y0, y1, x0, x1 = gt["concealment_bbox"]
            assert (mask[y0:y1, x0:x1] == 200).any()
            assert gt["concealment_mass_kg"] > 0
        else:
            assert not (mask == 200).any()


def test_declared_hs_codes_resolve_to_catalog(dataset):
    for r in _records(dataset):
        for it in r["declaration"]["items"]:
            assert hs_to_category(it["hs_code"]) in CATEGORY_KEYS


def test_ground_truth_not_leaked_into_declaration(dataset):
    """Model-facing blocks must not carry any ground-truth or latent fields."""
    for r in _records(dataset):
        blob = json.dumps([r["declaration"], r["shipper"], r["consignee"]])
        for forbidden in ("hidden_risk", "irregular", "concealment", "true_mass", "latent"):
            assert forbidden not in blob


def test_chronological_split(dataset):
    recs = _records(dataset)
    order = {"train": 0, "val": 1, "test": 2}
    seq = [order[r["split"]] for r in recs]
    assert seq == sorted(seq)
