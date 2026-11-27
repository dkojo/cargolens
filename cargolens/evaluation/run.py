"""Phase 5 evaluation: produce every number, table and figure for the dissertation in one reproducible run.

    python -m cargolens.evaluation.run

Inputs : data/synthetic/v2 (test split) and data/synthetic/stress (all), with analysis.jsonl from
         cargolens.risk.build, plus the saved risk models (full + ablations).
Outputs: docs/figures/*.png|svg, docs/figures/results.json, docs/evaluation.md (generated; edit the
         template here, not the output).
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import xgboost as xgb

from ..risk.metrics import per_type_detection
from ..risk.train import rules_score
from .costs import PARAM_NOTES, CostParams, Strategy, bootstrap, budget_for_detection, evaluate, params_dict, tornado

ROOT = Path(".")
FIG = ROOT / "docs" / "figures"

# Validated categorical slots (dataviz palette, slots 1-3 pass all-pairs CVD checks); random = neutral baseline.
COLORS = {"cargolens": "#2a78d6", "rules_only": "#eb6834", "context_only": "#1baf7a", "random": "#8a8a84",
          "scan_paper": "#6250d6"}
LABELS = {"cargolens": "CargoLens (full)", "rules_only": "Rules only (flag count)",
          "context_only": "Trader/route targeting", "random": "Random selection", "scan_paper": "Scan + paper ML (no context)"}
TYPE_LABELS = {"misdeclared_goods": "Misdeclared goods", "underdeclared_weight": "Under-declared weight",
               "concealment": "Concealment", "undeclared_items": "Undeclared goods",
               "hs_misclassification": "HS misclassification", "commercial_in_personal_effects": "Commercial goods in PE"}
INK, INK2, MUTED, GRID = "#0e1726", "#3a4556", "#6b7484", "#e2e5ea"


# ------------------------------------------------------------------ data
def load(data_dir: Path, split: str | None) -> dict:
    gt = {}
    for line in open(data_dir / "shipments.jsonl", encoding="utf-8"):
        r = json.loads(line)
        gt[r["shipment_id"]] = r["ground_truth"]
    rows = [json.loads(line) for line in open(data_dir / "analysis.jsonl", encoding="utf-8")]
    rows = [a for a in rows if split is None or a["split"] == split]
    g = [gt[a["shipment_id"]] for a in rows]
    types = np.array([x["irregularity_type"] for x in g])
    raw = np.array([float(x.get("revenue_at_risk_usd", 0.0)) for x in g])
    prohibited = np.array([bool(x.get("prohibited_goods", False)) for x in g])
    # Robust revenue credit: each caught shipment earns the WINSORISED mean revenue of its irregularity
    # type (capped at the type's 95th percentile). Raw per-shipment revenue is extremely skewed (e.g. one
    # misclassified cigarette consignment ~ $0.9M), so crediting raw values would reward luck, not targeting.
    unit = np.zeros(len(g))
    type_rev = {}
    for t in set(types[types != "clean"]):
        m = (types == t) & ~prohibited
        if m.any():
            cap = np.percentile(raw[m], 95)
            type_rev[str(t)] = float(np.minimum(raw[m], cap).mean())
            unit[types == t] = type_rev[str(t)]
    unit[prohibited] = 0.0
    return {"rows": rows, "y": np.array([int(x["is_irregular"]) for x in g]), "types": types,
            "revenue": unit, "revenue_raw": raw, "type_revenue": type_rev, "prohibited": prohibited}


def booster_scores(rows: list[dict], name: str) -> np.ndarray:
    path = ROOT / "models" / ("risk_xgb.json" if name == "cargolens" else f"risk_{name}.json")
    feats = json.loads(path.with_suffix(".meta.json").read_text())["features"]
    b = xgb.Booster()
    b.load_model(path)
    m = np.array([[r["features"][f] for f in feats] for r in rows], np.float32)
    return b.predict(xgb.DMatrix(m, feature_names=feats))


def strategies(d: dict) -> list[Strategy]:
    rng = np.random.default_rng(42)
    return [
        Strategy("random", LABELS["random"], rng.random(len(d["y"])), False),
        Strategy("context_only", LABELS["context_only"], booster_scores(d["rows"], "context_only"), False),
        Strategy("rules_only", LABELS["rules_only"], rules_score(d["rows"]), True),
        Strategy("scan_paper", LABELS["scan_paper"], booster_scores(d["rows"], "scan_paper"), True),
        Strategy("cargolens", LABELS["cargolens"], booster_scores(d["rows"], "cargolens"), True),
    ]


# ------------------------------------------------------------------ figure style
def style(ax, xlabel=None, ylabel=None, title=None):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    if xlabel:
        ax.set_xlabel(xlabel, color=INK2, fontsize=10)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK2, fontsize=10)
    if title:
        ax.set_title(title, color=INK, fontsize=11.5, loc="left", fontweight="bold", pad=10)


def save(fig, name: str):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{name}.png", dpi=200, bbox_inches="tight", facecolor="white")
    fig.savefig(FIG / f"{name}.svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def curve(y, score, prevalence, budgets):
    from .costs import select
    out = []
    for b in budgets:
        sel, w = select(y, score, b, prevalence)
        out.append(float((w * (y == 1) * sel).sum() / (w * (y == 1)).sum()))
    return out


# ------------------------------------------------------------------ main
def main() -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none"})
    base = CostParams()
    std = load(ROOT / "data/synthetic/v2", "test")
    hard = load(ROOT / "data/synthetic/stress", None)
    S_std, S_hard = strategies(std), strategies(hard)
    by = lambda S: {s.key: s for s in S}
    main_keys = ["random", "context_only", "rules_only", "cargolens"]
    budgets = [0.01, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30]
    results: dict = {"params": params_dict(base), "param_notes": PARAM_NOTES,
                     "n": {"standard_test": int(len(std["y"])), "stress": int(len(hard["y"]))},
                     "irregular": {"standard_test": int(std["y"].sum()), "stress": int(hard["y"].sum())},
                     "type_revenue_winsorised": {"standard": std["type_revenue"], "stress": hard["type_revenue"]}}

    # A. targeting performance (detection rate by budget) at 2% prevalence, both datasets
    results["targeting"] = {
        ds: {s.key: dict(zip([f"{b:.2f}" for b in budgets], curve(d["y"], s.score, base.prevalence, budgets)))
             for s in S} for ds, d, S in (("standard", std, S_std), ("stress", hard, S_hard))}

    # B. annual cost-effectiveness at a 5% inspection budget (2% prevalence), with bootstrap CIs
    B = 0.05
    results["at_5pct"] = {}
    for ds, d, S in (("standard", std, S_std), ("stress", hard, S_hard)):
        rows = {}
        for s in S:
            r = evaluate(s, d["y"], d["revenue"], d["prohibited"], B, base)
            r["ci"] = bootstrap(s, d["y"], d["revenue"], d["prohibited"], B, base, n_boot=400)
            rows[s.key] = r
        results["at_5pct"][ds] = rows

    # C. equal-detection view: inspections needed to catch 80% / 90%
    results["equal_detection"] = {}
    for ds, d, S in (("standard", std, S_std), ("stress", hard, S_hard)):
        out = {}
        for s in S:
            out[s.key] = {}
            for tgt in (0.8, 0.9):
                b = budget_for_detection(s, d["y"], tgt, base.prevalence)
                r = evaluate(s, d["y"], d["revenue"], d["prohibited"], b, base)
                out[s.key][f"{tgt:.1f}"] = {"budget": b, "inspections": r["inspections"],
                                            "agency_cost_usd": r["agency_cost_usd"], "trader_burden_usd": r["trader_burden_usd"],
                                            "net_benefit_usd": r["net_benefit_usd"]}
        results["equal_detection"][ds] = out

    # D. prevalence sensitivity (5% budget)
    prevs = [0.005, 0.01, 0.02, 0.03, 0.05]
    results["prevalence_sweep"] = {
        ds: {s.key: [evaluate(s, d["y"], d["revenue"], d["prohibited"], B, replace(base, prevalence=p)) for p in prevs]
             for s in S if s.key in main_keys} for ds, d, S in (("standard", std, S_std), ("stress", hard, S_hard))}

    # E. per-type detection at a 25% budget (native prevalence ~20-22%, so every irregular COULD be caught:
    #    the bars then measure ranking quality per type, not the budget ceiling)
    results["per_type_10pct"] = {
        ds: {k: per_type_detection(d["types"], d["y"], by(S)[k].score, 0.25) for k in ("context_only", "cargolens")}
        for ds, d, S in (("standard", std, S_std), ("stress", hard, S_hard))}

    # F. tornado: advantage of CargoLens over trader/route targeting (net benefit, 5% budget, standard data)
    def advantage(p: CostParams) -> float:
        a = evaluate(by(S_std)["cargolens"], std["y"], std["revenue"], std["prohibited"], B, p)["net_benefit_usd"]
        c = evaluate(by(S_std)["context_only"], std["y"], std["revenue"], std["prohibited"], B, p)["net_benefit_usd"]
        return a - c
    results["advantage_base_usd"] = advantage(base)
    results["tornado"] = tornado(base, advantage, [k for k in params_dict(base)], swing=0.5)
    results["break_even_system_cost_usd"] = base.system_cost_usd + advantage(base)

    (FIG).mkdir(parents=True, exist_ok=True)
    (FIG / "results.json").write_text(json.dumps(results, indent=2, default=float))
    figures(results, std, hard, S_std, S_hard, budgets, base)
    write_report(results, base)
    print("Evaluation written: docs/evaluation.md, docs/figures/")


# ------------------------------------------------------------------ figures
def figures(R, std, hard, S_std, S_hard, budgets, base):
    keys = ["random", "context_only", "rules_only", "cargolens"]
    xs = [b * 100 for b in budgets]

    # Fig 1: targeting curves (standard)
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    for k in keys:
        ys = [v * 100 for v in R["targeting"]["standard"][k].values()]
        ax.plot(xs, ys, color=COLORS[k], lw=2, ls="--" if k == "random" else "-",
                marker=None if k == "random" else "o", ms=4.5, mec="white", mew=1.2, label=LABELS[k])
        ax.annotate(LABELS[k], (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8.5, color=INK2)
    style(ax, "Containers physically inspected (% of arrivals)", "Irregular shipments caught (%)",
          "Fig. 1  Detection vs inspection budget (irregularity rate 2%, held-out test)")
    ax.set_ylim(0, 102); ax.set_xlim(0, 30)
    ax.legend(frameon=False, fontsize=8.5, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    ax.margins(x=0)
    fig.subplots_adjust(right=0.78)
    save(fig, "fig1_targeting_curves")

    # Fig 2: cost per detection at 5% budget (standard), with 95% CI
    rows = [R["at_5pct"]["standard"][k] for k in keys]
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    vals = [r["cost_per_detection_usd"] for r in rows]
    lo = [r["cost_per_detection_usd"] - r["ci"]["cost_per_detection_usd"][0] for r in rows]
    hi = [r["ci"]["cost_per_detection_usd"][1] - r["cost_per_detection_usd"] for r in rows]
    yy = np.arange(len(keys))[::-1]
    ax.barh(yy, vals, color=[COLORS[k] for k in keys], height=0.55, xerr=[lo, hi],
            error_kw={"ecolor": INK2, "elinewidth": 1, "capsize": 3})
    tops = [r["ci"]["cost_per_detection_usd"][1] for r in rows]
    span = max(tops)
    for y_, v, top, r in zip(yy, vals, tops, rows):
        ax.text(top + span * 0.02, y_, f"${v:,.0f}  ({r['detection_rate'] * 100:.0f}% caught)", va="center", fontsize=8.5, color=INK2)
    ax.set_yticks(yy, [LABELS[k] for k in keys], fontsize=9, color=INK2)
    style(ax, "Agency cost per irregular shipment detected (USD, 95% bootstrap CI)", None,
          "Fig. 2  Cost per detection when inspecting 5% of containers")
    ax.grid(axis="y", visible=False); ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_xlim(0, span * 1.45)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    save(fig, "fig2_cost_per_detection")

    # Fig 3: net benefit vs prevalence (standard)
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    prevs = [r["prevalence"] * 100 for r in R["prevalence_sweep"]["standard"]["cargolens"]]
    for k in keys:
        ys = [r["net_benefit_usd"] / 1e6 for r in R["prevalence_sweep"]["standard"][k]]
        ax.plot(prevs, ys, color=COLORS[k], lw=2, ls="--" if k == "random" else "-", marker="o", ms=4.5,
                mec="white", mew=1.2, label=LABELS[k])
        ax.annotate(LABELS[k], (prevs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=8.5, color=INK2)
    ax.axhline(0, color=MUTED, lw=0.8)
    style(ax, "Share of containers that are irregular (%)", "Net benefit per year (USD millions)",
          "Fig. 3  Revenue recovered minus agency cost, 5% inspection budget")
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    fig.subplots_adjust(right=0.78)
    save(fig, "fig3_prevalence_sensitivity")

    # Fig 4: robustness (a) curves standard vs stress (b) per-type detection
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1, 1.25]})
    for k in ("context_only", "cargolens"):
        for ds, ls in (("standard", "-"), ("stress", ":")):
            ys = [v * 100 for v in R["targeting"][ds][k].values()]
            a1.plot(xs, ys, color=COLORS[k], lw=2, ls=ls, marker="o" if ds == "standard" else "s", ms=4,
                    mec="white", mew=1, label=f"{LABELS[k]}, {ds}")
    style(a1, "Containers inspected (%)", "Irregular shipments caught (%)", "Fig. 4a  Standard vs stress-test data")
    a1.set_ylim(0, 102); a1.set_xlim(0, 30)
    a1.legend(frameon=False, fontsize=8, loc="lower right")
    types = [t for t in TYPE_LABELS if t in R["per_type_10pct"]["standard"]["cargolens"]]
    x = np.arange(len(types))
    w = 0.38
    s_vals = [R["per_type_10pct"]["standard"]["cargolens"].get(t, 0) * 100 for t in types]
    h_vals = [R["per_type_10pct"]["stress"]["cargolens"].get(t, 0) * 100 for t in types]
    a2.bar(x - w / 2 - 0.01, s_vals, w, color=COLORS["cargolens"], label="Standard (v2 test)")
    a2.bar(x + w / 2 + 0.01, h_vals, w, color=COLORS["scan_paper"], label="Stress test")
    for xi, v in zip(x, s_vals):
        a2.text(xi - w / 2, v + 1.5, f"{v:.0f}", ha="center", fontsize=7.5, color=INK2)
    for xi, v in zip(x, h_vals):
        a2.text(xi + w / 2, v + 1.5, f"{v:.0f}", ha="center", fontsize=7.5, color=INK2)
    short = {"misdeclared_goods": "Misdeclared\ngoods", "underdeclared_weight": "Under-declared\nweight",
             "concealment": "Conceal-\nment", "undeclared_items": "Undeclared\ngoods",
             "hs_misclassification": "HS mis-\nclassification", "commercial_in_personal_effects": "Commercial\nin PE"}
    a2.set_xticks(x, [short[t] for t in types], fontsize=7.5, color=INK2)
    style(a2, None, "Caught when inspecting top 25% (%)", "Fig. 4b  CargoLens detection by irregularity type")
    a2.set_ylim(0, 118)
    a2.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    fig.tight_layout()
    save(fig, "fig4_stress_robustness")

    # Fig 5: tornado
    T = R["tornado"]
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    yy = np.arange(len(T))[::-1]
    for y_, t in zip(yy, T):
        ax.barh(y_, t["low"] / 1e6, color="#2a78d6", height=0.55)
        ax.barh(y_, t["high"] / 1e6, color="#e34948", height=0.55)
    ax.axvline(0, color=INK2, lw=1)
    ax.set_yticks(yy, [t["param"].replace("_", " ") for t in T], fontsize=8.5, color=INK2)
    style(ax, f"Change in CargoLens advantage over trader/route targeting (USD millions/yr; base ${R['advantage_base_usd'] / 1e6:,.2f}M)",
          None, "Fig. 5  Which assumptions matter? (each parameter -50% / +50%)")
    ax.grid(axis="y", visible=False); ax.grid(axis="x", color=GRID, linewidth=0.8)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color="#2a78d6", label="parameter -50%"), Patch(color="#e34948", label="parameter +50%")],
              frameon=False, fontsize=8.5, loc="lower right")
    save(fig, "fig5_tornado")


# ------------------------------------------------------------------ report
def _m(v):
    sign = "−" if v < 0 else ""
    v = abs(v)
    return f"{sign}${v / 1e6:,.2f}M" if v >= 1e6 else f"{sign}${v:,.0f}"


def write_report(R, base: CostParams):
    keys = ["random", "context_only", "rules_only", "scan_paper", "cargolens"]
    L = []
    w = L.append
    w("# Evaluation: targeting performance and cost-effectiveness\n")
    w("*Generated by `python -m cargolens.evaluation.run`. Do not edit by hand; edit the template in "
      "`cargolens/evaluation/run.py` and re-run.*\n")
    w("> **All money and time parameters are placeholders** (table 6). Detection figures come from the models; "
      "economic figures are only as good as these inputs. Synthetic data makes all results upper bounds; the stress "
      "test (section 4) shows how far they fall on harder data the models never trained on.\n")
    w(f"Data: standard held-out test set **{R['n']['standard_test']}** shipments ({R['irregular']['standard_test']} irregular); "
      f"stress test **{R['n']['stress']}** shipments ({R['irregular']['stress']} irregular), never used in training. "
      f"Figures are re-weighted to a **{base.prevalence:.0%} irregularity rate** unless stated.\n")

    w("## 1. Detection at a given inspection budget\n")
    w("Share of irregular shipments caught when physically inspecting the top x% of arrivals ranked by each strategy (Fig. 1).\n")
    bs = ["0.01", "0.02", "0.05", "0.10", "0.20"]
    for ds in ("standard", "stress"):
        w(f"**{ds.title()} data**\n")
        w("| Strategy | " + " | ".join(f"{float(b):.0%}" for b in bs) + " |")
        w("|---|" + "---|" * len(bs))
        for k in keys:
            w(f"| {LABELS[k]} | " + " | ".join(f"{R['targeting'][ds][k][b]:.0%}" for b in bs) + " |")
        w("")
    w("![Fig. 1](figures/fig1_targeting_curves.png)\n")

    w(f"## 2. Annual cost-effectiveness at a 5% inspection budget\n")
    w(f"Port with {base.containers_per_year:,} containers/year, {base.prevalence:.0%} irregular, 5% inspected "
      f"({int(base.containers_per_year * 0.05):,} examinations). 95% bootstrap intervals in brackets.\n")
    for ds in ("standard", "stress"):
        w(f"**{ds.title()} data**\n")
        w("| Strategy | Caught | Hit rate | Detections/yr | Revenue recovered | Prohibited seizures | Agency cost | Cost per detection | Net benefit | Officer screening hours |")
        w("|---|---|---|---|---|---|---|---|---|---|")
        for k in keys:
            r = R["at_5pct"][ds][k]
            ci_d, ci_c = r["ci"]["detection_rate"], r["ci"]["cost_per_detection_usd"]
            w(f"| {LABELS[k]} | {r['detection_rate']:.0%} [{ci_d[0]:.0%}–{ci_d[1]:.0%}] | {r['hit_rate']:.0%} | "
              f"{r['detections']:,.0f} | {_m(r['revenue_usd'])} | {r['seizures_prohibited']:,.0f} | {_m(r['agency_cost_usd'])} | "
              f"{_m(r['cost_per_detection_usd'])} [{_m(ci_c[0])}–{_m(ci_c[1])}] | {_m(r['net_benefit_usd'])} | {r['screening_hours']:,.0f} |")
        w("")
    w("![Fig. 2](figures/fig2_cost_per_detection.png)\n")

    w("## 3. Equal-detection view: what it takes to catch 90%\n")
    w("Inspections (and their cost) each strategy needs to catch 80% or 90% of irregular shipments. The *trader burden* "
      "is the delay cost imposed on honest traders whose containers are opened.\n")
    for ds in ("standard", "stress"):
        w(f"**{ds.title()} data**\n")
        w("| Strategy | Budget for 80% | Budget for 90% | Inspections/yr for 90% | Agency cost for 90% | Trader burden for 90% |")
        w("|---|---|---|---|---|---|")
        for k in keys:
            e = R["equal_detection"][ds][k]
            w(f"| {LABELS[k]} | {e['0.8']['budget']:.1%} | {e['0.9']['budget']:.1%} | {e['0.9']['inspections']:,.0f} | "
              f"{_m(e['0.9']['agency_cost_usd'])} | {_m(e['0.9']['trader_burden_usd'])} |")
        w("")

    w("## 4. Robustness: the stress test\n")
    s5, h5 = R["at_5pct"]["standard"]["cargolens"], R["at_5pct"]["stress"]["cargolens"]
    c5h = R["at_5pct"]["stress"]["context_only"]
    w(f"On harder data, with subtler concealments, front-loaded misdeclarations, smaller weight gaps, noisier scans and more "
      f"innocent-looking personal-effects abuse, and **no retraining**, CargoLens's detection at a 5% budget moves from "
      f"**{s5['detection_rate']:.0%}** to **{h5['detection_rate']:.0%}**. It still compares with **{c5h['detection_rate']:.0%}** for "
      f"trader/route targeting on the same data. The gap between the two datasets is the honest range to quote.\n")
    w("Detection by type when inspecting the top 25% (native prevalence ~20-22%, so every irregular shipment could be caught):\n")
    w("| Irregularity | Standard: CargoLens | Stress: CargoLens | Stress: trader/route |")
    w("|---|---|---|---|")
    for t, lab in TYPE_LABELS.items():
        if t in R["per_type_10pct"]["standard"]["cargolens"]:
            w(f"| {lab} | {R['per_type_10pct']['standard']['cargolens'][t]:.0%} | {R['per_type_10pct']['stress']['cargolens'].get(t, 0):.0%} | "
              f"{R['per_type_10pct']['stress']['context_only'].get(t, 0):.0%} |")
    w("\n![Fig. 4](figures/fig4_stress_robustness.png)\n")

    w("## 5. Sensitivity\n")
    w("**Irregularity rate.** Net benefit at a 5% budget across irregularity rates (Fig. 3):\n")
    prevs = [r["prevalence"] for r in R["prevalence_sweep"]["standard"]["cargolens"]]
    w("| Strategy | " + " | ".join(f"{p:.1%}" for p in prevs) + " |")
    w("|---|" + "---|" * len(prevs))
    for k in ["random", "context_only", "rules_only", "cargolens"]:
        w(f"| {LABELS[k]} | " + " | ".join(_m(r["net_benefit_usd"]) for r in R["prevalence_sweep"]["standard"][k]) + " |")
    w("\n![Fig. 3](figures/fig3_prevalence_sensitivity.png)\n")
    w(f"**Cost assumptions.** At base values, CargoLens's annual net-benefit advantage over trader/route targeting is "
      f"**{_m(R['advantage_base_usd'])}**. It would only vanish if the analytics cost more than "
      f"**{_m(R['break_even_system_cost_usd'])} a year** to run. Varying each parameter by ±50% (Fig. 5):\n")
    w("| Parameter | Base | −50% | +50% |")
    w("|---|---|---|---|")
    for t in R["tornado"]:
        w(f"| {t['param'].replace('_', ' ')} | {t['base_value']:,} | {_m(t['low'])} | {_m(t['high'])} |")
    w("\n![Fig. 5](figures/fig5_tornado.png)\n")

    w("**Revenue credit per detection** (winsorised mean by irregularity type, fictional tariff; concealment = prohibited goods, not priced):\n")
    w("| Irregularity | Standard | Stress |")
    w("|---|---|---|")
    for t, lab in TYPE_LABELS.items():
        if t in R["type_revenue_winsorised"]["standard"]:
            w(f"| {lab} | {_m(R['type_revenue_winsorised']['standard'][t])} | {_m(R['type_revenue_winsorised']['stress'].get(t, 0))} |")
    w("")
    w("Inspection cost and trader delay do not change the *difference* between strategies at a fixed inspection budget "
      "(every strategy opens the same number of containers), so they sit at zero in the tornado. They matter in the "
      "equal-detection view (section 3), where better targeting means far fewer inspections.\n")
    w("## 6. Parameters (placeholders, to be replaced with sourced figures)\n")
    w("| Parameter | Value | Note |")
    w("|---|---|---|")
    for k, v in R["params"].items():
        w(f"| {k} | {v:,} | {PARAM_NOTES[k]} |")
    w("")
    w("## 7. How to read these results\n")
    w("- **Detection and hit-rate figures** are measured on held-out data and are robust to the cost assumptions.\n"
      "- **Money figures** scale with the placeholders. The tornado chart shows the conclusion's dependence on each one; "
      "replace the most influential ones with sourced values first.\n"
      "- **Revenue** uses the fictional tariff. Prohibited-goods seizures are counted, not priced, so the economic case is conservative.\n"
      "- **Trader burden** is reported separately: fewer pointless inspections of honest traders is a benefit to trade "
      "facilitation that a pure revenue view misses.\n"
      "- **Upper bounds:** synthetic data. The stress test gives a lower anchor; real-data validation is the next step.\n")
    (ROOT / "docs" / "evaluation.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
