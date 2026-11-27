"""Targeting metrics in the language of border operations (not just ML scores).

Key idea: an inspection *budget* is the share of containers officers can physically examine.
For a ranking we ask: within that budget, what share of irregular containers is caught
(detection rate), and how many inspections find something (hit rate)?

Because the synthetic data over-represents irregulars (20%), every metric can be re-weighted
to a realistic prevalence (e.g. 2%). Irregular rows get weight w and clean rows weight 1, so
the weighted population has the target prevalence. Ranking quality is unchanged by this, but
hit rates and budgets are not, and those drive cost-effectiveness.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


def prevalence_weights(y: np.ndarray, prevalence: float | None) -> np.ndarray:
    if prevalence is None:
        return np.ones(len(y))
    pos, neg = y.sum(), len(y) - y.sum()
    w_pos = (prevalence / (1 - prevalence)) * neg / max(1, pos)
    return np.where(y == 1, w_pos, 1.0)


def at_budget(y: np.ndarray, score: np.ndarray, budget: float, prevalence: float | None = None) -> dict:
    w = prevalence_weights(y, prevalence)
    order = np.argsort(-score, kind="stable")
    yw, ww = y[order], w[order]
    cum = np.cumsum(ww) / ww.sum()
    sel = cum <= budget + 1e-12
    if not sel.any():
        sel[0] = True
    caught = (yw[sel] * ww[sel]).sum()
    total_pos = (y * w).sum()
    inspected = ww[sel].sum()
    return {"budget": budget, "detection_rate": float(caught / total_pos), "hit_rate": float(caught / inspected)}


def budget_for_detection(y: np.ndarray, score: np.ndarray, target: float, prevalence: float | None = None) -> float:
    """Smallest inspection budget that reaches `target` detection rate."""
    w = prevalence_weights(y, prevalence)
    order = np.argsort(-score, kind="stable")
    yw, ww = y[order], w[order]
    cum_pos = np.cumsum(yw * ww) / (y * w).sum()
    idx = int(np.searchsorted(cum_pos, target))
    return float(np.cumsum(ww)[min(idx, len(ww) - 1)] / ww.sum())


def summary(y: np.ndarray, score: np.ndarray, budgets=(0.05, 0.10, 0.20), prevalences=(None, 0.05, 0.02)) -> dict:
    out = {"roc_auc": float(roc_auc_score(y, score)), "average_precision": float(average_precision_score(y, score))}
    for prev in prevalences:
        key = "native" if prev is None else f"prev_{prev:g}"
        out[key] = {
            "budgets": [at_budget(y, score, b, prev) for b in budgets],
            "budget_for_90pct_detection": budget_for_detection(y, score, 0.90, prev),
        }
    return out


def per_type_detection(types: np.ndarray, y: np.ndarray, score: np.ndarray, budget: float) -> dict:
    """Detection rate per irregularity type when inspecting the top `budget` share (native prevalence)."""
    k = max(1, int(round(budget * len(score))))
    selected = np.zeros(len(score), bool)
    selected[np.argsort(-score, kind="stable")[:k]] = True
    return {t: round(float(selected[(types == t)].mean()), 3) for t in sorted(set(types[y == 1]))}
