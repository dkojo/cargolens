"""Cost-effectiveness model for inspection-targeting strategies.

Every monetary or time parameter below is a PLACEHOLDER, chosen to be plausible and clearly
labelled. They should be replaced with figures from the project owner's agency or from the
literature before any number is quoted as a finding. The sensitivity analysis (tornado chart)
shows which parameters actually move the conclusions, so the effort of sourcing them can be
focused there.

Model (per year, for one port):
    inspections      = N * budget
    detections       = N * prevalence * detection_rate(strategy, budget)
    revenue          = detections_of_dutiable_fraud * mean revenue recovered per such detection
    seizures         = detections of prohibited goods (concealment cases), counted, not priced
    agency cost      = inspections * inspection_cost + screening_hours * officer_rate + system_cost
    trader burden    = compliant containers inspected * trader_delay_cost   (cost borne by honest trade)
    net benefit      = revenue - agency cost
    cost / detection = agency cost / detections
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np

from ..risk.metrics import prevalence_weights


@dataclass(frozen=True)
class CostParams:
    containers_per_year: int = 100_000      # a mid-sized container port
    prevalence: float = 0.02                # share of containers that are irregular
    inspection_cost_usd: float = 500.0      # one physical examination (devanning, labour, equipment)
    trader_delay_usd: float = 250.0         # cost to the trader of one inspection (dwell time, handling)
    officer_cost_per_hour: float = 40.0     # fully loaded officer cost
    review_min_manual: float = 4.0          # officer minutes to review one scan image unaided
    review_min_assisted: float = 1.5        # ...with goods map, weight check and reason cards
    system_cost_usd: float = 120_000.0      # production running cost of the analytics (PoC hosting is ~$250/yr)
    revenue_scale: float = 1.0              # multiplier on revenue per detection (1.0 = the fictional tariff)


PARAM_NOTES: dict[str, str] = {
    "containers_per_year": "Placeholder: mid-sized port. Replace with the port's annual scanned volume.",
    "prevalence": "Placeholder: irregularity rates are typically low single-digit percent; swept 0.5-5%.",
    "inspection_cost_usd": "Placeholder: full physical examination incl. labour, equipment, handling.",
    "trader_delay_usd": "Placeholder: dwell time, demurrage and handling borne by the trader per inspection.",
    "officer_cost_per_hour": "Placeholder: fully loaded hourly cost of an image-analysis officer.",
    "review_min_manual": "Placeholder: time to interpret one cargo X-ray image without decision support.",
    "review_min_assisted": "Placeholder: time with goods map, physics weight check and reason cards.",
    "system_cost_usd": "Placeholder: production hosting, maintenance and staff for the analytics tier.",
    "revenue_scale": "Scales revenue per detection; 1.0 = the fictional tariff. The most uncertain input: calibrate against real duty-recovery data.",
}


@dataclass
class Strategy:
    key: str
    label: str
    score: np.ndarray
    uses_scan_analysis: bool   # assisted image review + system cost apply


def select(y: np.ndarray, score: np.ndarray, budget: float, prevalence: float) -> tuple[np.ndarray, np.ndarray]:
    """Rows selected for inspection when inspecting the top `budget` share of a population re-weighted to `prevalence`.

    Returns (selected mask, row weights).
    """
    w = prevalence_weights(y, prevalence)
    order = np.argsort(-score, kind="stable")
    cum = np.cumsum(w[order]) / w.sum()
    chosen = order[cum <= budget + 1e-12]
    if len(chosen) == 0:
        chosen = order[:1]
    sel = np.zeros(len(y), bool)
    sel[chosen] = True
    return sel, w


def evaluate(strategy: Strategy, y: np.ndarray, revenue: np.ndarray, prohibited: np.ndarray,
             budget: float, p: CostParams) -> dict:
    sel, w = select(y, strategy.score, budget, p.prevalence)
    pos = y == 1
    dr = float((w * pos * sel).sum() / (w * pos).sum())
    caught = pos & sel
    dutiable_caught = caught & ~prohibited
    share_prohibited = float(prohibited[caught].mean()) if caught.any() else 0.0
    mean_rev = float(revenue[dutiable_caught].mean()) if dutiable_caught.any() else 0.0

    n = p.containers_per_year
    inspections = n * budget
    detections = n * p.prevalence * dr
    seizures = detections * share_prohibited
    revenue_total = (detections - seizures) * mean_rev * p.revenue_scale
    review_min = p.review_min_assisted if strategy.uses_scan_analysis else p.review_min_manual
    screening_hours = n * review_min / 60
    agency_cost = inspections * p.inspection_cost_usd + screening_hours * p.officer_cost_per_hour \
        + (p.system_cost_usd if strategy.uses_scan_analysis else 0.0)
    compliant_inspected = max(0.0, inspections - detections)
    return {
        "strategy": strategy.key, "label": strategy.label, "budget": budget, "prevalence": p.prevalence,
        "detection_rate": dr, "inspections": inspections, "detections": detections,
        "hit_rate": detections / inspections if inspections else 0.0,
        "seizures_prohibited": seizures, "revenue_usd": revenue_total,
        "screening_hours": screening_hours, "agency_cost_usd": agency_cost,
        "cost_per_detection_usd": agency_cost / detections if detections else float("inf"),
        "net_benefit_usd": revenue_total - agency_cost,
        "compliant_inspected": compliant_inspected,
        "trader_burden_usd": compliant_inspected * p.trader_delay_usd,
    }


def budget_for_detection(strategy: Strategy, y: np.ndarray, target: float, prevalence: float) -> float:
    w = prevalence_weights(y, prevalence)
    order = np.argsort(-strategy.score, kind="stable")
    cum_pos = np.cumsum((w * (y == 1))[order]) / (w * (y == 1)).sum()
    idx = int(np.searchsorted(cum_pos, target))
    return float(np.cumsum(w[order])[min(idx, len(order) - 1)] / w.sum())


def bootstrap(strategy: Strategy, y, revenue, prohibited, budget: float, p: CostParams,
              n_boot: int = 500, seed: int = 0) -> dict[str, tuple[float, float]]:
    """95% percentile intervals for detection rate and cost per detection (resampling the test set)."""
    rng = np.random.default_rng(seed)
    drs, cpds = [], []
    n = len(y)
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        if y[idx].sum() == 0:
            continue
        s = Strategy(strategy.key, strategy.label, strategy.score[idx], strategy.uses_scan_analysis)
        r = evaluate(s, y[idx], revenue[idx], prohibited[idx], budget, p)
        drs.append(r["detection_rate"])
        cpds.append(r["cost_per_detection_usd"])
    q = lambda a: (float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5)))
    return {"detection_rate": q(drs), "cost_per_detection_usd": q(cpds)}


def tornado(base: CostParams, run, keys: list[str], swing: float = 0.5) -> list[dict]:
    """Change each parameter by -/+ `swing` and record the effect on run(params) -> float."""
    ref = run(base)
    rows = []
    for k in keys:
        v = getattr(base, k)
        lo, hi = run(replace(base, **{k: type(v)(v * (1 - swing))})), run(replace(base, **{k: type(v)(v * (1 + swing))}))
        rows.append({"param": k, "low": lo - ref, "high": hi - ref, "base_value": v})
    return sorted(rows, key=lambda r: -max(abs(r["low"]), abs(r["high"])))


def params_dict(p: CostParams) -> dict:
    return asdict(p)
