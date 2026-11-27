"""Tests for the cost-effectiveness model: the arithmetic the dissertation's economic claims rest on."""

import numpy as np
import pytest

from cargolens.evaluation.costs import CostParams, Strategy, budget_for_detection, evaluate, select


@pytest.fixture
def data():
    rng = np.random.default_rng(0)
    y = np.array([1] * 40 + [0] * 160)
    revenue = np.where(y == 1, 10_000.0, 0.0)
    prohibited = np.zeros(200, bool)
    perfect = np.where(y == 1, 1.0, 0.0) + rng.random(200) * 0.01
    noise = rng.random(200)
    return y, revenue, prohibited, perfect, noise


def test_prevalence_reweighting_controls_population_share(data):
    y, *_, perfect, _ = data
    sel, w = select(y, perfect, budget=0.02, prevalence=0.02)
    # At 2% prevalence a perfect ranker inspecting 2% inspects (almost) only irregular shipments.
    assert (w[sel] * (y[sel] == 1)).sum() / w[sel].sum() > 0.95


def test_perfect_ranker_catches_everything_with_budget_equal_to_prevalence(data):
    y, revenue, prohibited, perfect, _ = data
    p = CostParams(prevalence=0.02)
    r = evaluate(Strategy("perfect", "perfect", perfect, True), y, revenue, prohibited, 0.021, p)
    assert r["detection_rate"] > 0.95


def test_random_detection_rate_tracks_budget(data):
    y, revenue, prohibited, _, noise = data
    r = evaluate(Strategy("random", "random", noise, False), y, revenue, prohibited, 0.5, CostParams())
    assert 0.3 < r["detection_rate"] < 0.7


def test_accounting_identities(data):
    y, revenue, prohibited, perfect, _ = data
    p = CostParams()
    r = evaluate(Strategy("s", "s", perfect, True), y, revenue, prohibited, 0.05, p)
    assert r["inspections"] == pytest.approx(p.containers_per_year * 0.05)
    expected_cost = (r["inspections"] * p.inspection_cost_usd
                     + p.containers_per_year * p.review_min_assisted / 60 * p.officer_cost_per_hour + p.system_cost_usd)
    assert r["agency_cost_usd"] == pytest.approx(expected_cost)
    assert r["net_benefit_usd"] == pytest.approx(r["revenue_usd"] - r["agency_cost_usd"])
    assert r["cost_per_detection_usd"] == pytest.approx(r["agency_cost_usd"] / r["detections"])


def test_prohibited_goods_are_counted_not_priced(data):
    y, revenue, _, perfect, _ = data
    prohibited = y == 1                       # every irregular is a concealment case
    r = evaluate(Strategy("s", "s", perfect, True), y, revenue, prohibited, 0.05, CostParams())
    assert r["revenue_usd"] == 0 and r["seizures_prohibited"] > 0


def test_better_ranking_needs_fewer_inspections_for_same_detection(data):
    y, _, _, perfect, noise = data
    good = budget_for_detection(Strategy("g", "g", perfect, True), y, 0.9, 0.02)
    bad = budget_for_detection(Strategy("b", "b", noise, False), y, 0.9, 0.02)
    assert good < 0.05 < bad
