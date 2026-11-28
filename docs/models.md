# Model card: CargoLens models (dataset v2)

Evaluated 27 Nov 2026 on the held-out **test split** of dataset v2: 600 shipments, the last
15% by arrival date, 22.2% irregular, across 6 irregularity types. The test split was used
once, after all choices were fixed on validation. Earlier v1 results are summarised in §8.

> **Read this first: these are upper-bound results.** The data is synthetic and its scan
> signatures are cleaner than real cargo images. The numbers show that the *method* works
> end to end. They do **not** predict real-world accuracy. A stress test on harder data is
> scheduled for Phase 5.

## 1. Components

| Component | Type | Trained on | Output |
|---|---|---|---|
| Declaration parser | rules + fictional tariff | — | goods & duty per line, description-vs-code check, value/kg check, misclassification targets, repeated relief claims |
| Weight check | physics (Beer-Lambert) | uncertainty measured on clean train scans | scan weight, z-score vs declared |
| Scan model | U-Net, 1.9 M params, 12 classes | 2,800 train scans (+2 cross-fit halves) | per-pixel goods type (9) and concealment probability |
| Mismatch engine | rules over the above | thresholds set on validation | reason cards with evidence, regions and estimated duty at stake |
| Risk ranker | XGBoost (monotone), TreeSHAP | out-of-fold evidence, 2,800 train shipments | 0–100 score, band, top factors |

## 2. Scan model (validation split, 600 scans)

| Model | Best epoch | Goods mIoU (9 classes) | Concealment IoU |
|---|---|---|---|
| full (deployed) | 25 / 25 | 0.991 | 0.854 |
| fold A (cross-fit) | 23 / 25 | 0.985 | 0.710 |
| fold B (cross-fit) | 21 / 25 | 0.988 | 0.783 |

The half-models are weaker than the full model, as expected with half the data. The risk ranker
learns from their outputs, so it is, if anything, *cautious* about trusting scan evidence.

## 3. Does the right reason fire? (test split)

| Irregularity type | n | Expected flag | Fires |
|---|---|---|---|
| Misdeclared goods | 26 | Goods mismatch | **100%** |
| Undeclared items | 14 | Undeclared goods / weight excess | **100%** |
| Commercial goods in personal effects | 11 | Commercial quantity / repeat relief pattern | **91%** |
| Under-declared weight | 24 | Cargo heavier than declared | **88%** |
| Concealment | 29 | Possible concealment | **86%** |
| HS misclassification | 29 | Description contradicts code | **31%**: all 9 honest-description cases; none of the 20 with a matched description (by design, see below) |

False alarms on the 467 clean test shipments: weight excess 0.9%, concealment 0.2%, repeat
relief pattern 0.2%, repeated-claims note 1.5%. Every other flag: 0%.

**HS misclassification with a matched description** (e.g. TVs entered as "Computer monitors"
with a monitor-like value) leaves no contradiction in the paperwork, and the goods look the
same in a scan. Only context can catch it: the code being a common misclassification target,
the duty gap, the shipper's history. The risk ranker still places **72%** of all
misclassifications in the top 20% of the queue. This is an honest limitation and a good
discussion point: some fraud is invisible to imaging and needs intelligence and post-clearance audit.

## 4. Risk ranking: targeting performance (test split)

**Inspection budget** = share of containers officers physically examine.

| Ranking method | AUC | Detection @ 5% budget, 2% prevalence | Hit rate there | Budget for 90% detection, 2% prevalence |
|---|---|---|---|---|
| Random selection | 0.52 | 9.8% | 4.1% | 90.6% |
| Context only (trader + route) | 0.742 | 30.8% | 12.8% | 67.7% |
| Rules only (flag count) | 0.949 | 83.5% | 34.7% | 26.8% |
| Scan + paper (no context) | 0.973 | 84.2% | 34.9% | 8.5% |
| **Full model** | **0.985** | **91.7%** | **36.8%** | **3.9%** |

Random selection is one random draw over only 133 irregular test shipments, so its row is noisy (the
expected detection at a 5% budget is 5%). Hit rates here use the training-time re-weighting and differ from
[evaluation.md](evaluation.md) in the first decimal place. **For the dissertation, cite evaluation.md**, which
recomputes every strategy with one method, adds bootstrap confidence intervals, and gives random 4.5%.

Per-type detection when inspecting the top 20% (native prevalence): misdeclared goods 100%,
undeclared items 100%, commercial goods in personal effects 91%, concealment 86%, under-declared
weight 83%, HS misclassification 72%.

**What this means for the dissertation.**
- Targeting on trader and route data alone, which is broadly how manifest-based risk systems
  work, needs about **68%** of containers inspected to catch 90% of irregulars in this simulation.
- Adding scan-vs-declaration comparison and the learned ranker brings that to about **4%**.
- On v2's harder data, the ML ranker clearly beats the transparent rules-only baseline
  (3.9% vs 26.8%). It earns its place by combining weak, mixed signals that no single rule
  captures. The ablation is the evidence for each component's contribution.
- Every irregular shipment records its **revenue at stake** (true minus declared duty). The
  app's dashboard shows revenue recoverable per inspection budget for the cost-effectiveness model.

## 5. The repeated-relief pattern (project owner's field case)

A private importer brings one or two identical laptops in each "personal effects" shipment.
In a single scan this looks exactly like an honest household move (both appear in v2). CargoLens
handles it with **memory across trips**: the importer's claim count over 12 months is a rules
flag and a risk feature. When electronics appear again in a frequent claimant's personal effects,
a combined *repeat relief pattern* card explains the reasoning. The scan alone cannot settle such
a case; the record of past claims is what makes it visible.

## 6. Explainability

- Every flag carries a plain-language explanation, its source (physics / rules / AI / rules + AI),
  numeric evidence, image regions where relevant, and estimated duty at stake where meaningful
  (enforced by tests).
- The goods map *is* the model's prediction; no post-hoc saliency method is used.
- Risk scores come with exact additive TreeSHAP contributions. One-hot groups (origin, route) are merged.
- Monotone constraints: more evidence can never lower risk; trusted-trader status can never raise it.
- Risk bands: **high** = riskiest 10% of validation shipments, **medium** = next 15%. The queue
  is ordered by the underlying probability, so ties at a displayed score of 100 keep a meaningful order.

## 7. Limitations

1. Synthetic data: clean textures, one scanner model, 40 ft containers only, no adversarial adaptation.
2. Single-energy physics: no organic/metal discrimination.
3. Package counts are estimated only coarsely (from area), and only for personal effects.
4. Probabilities are calibrated to the ~20% training mix. Under realistic prevalence the
   *ranking* holds, but raw probabilities read high. Bands (percentiles) are used for that reason.
5. Small test set per type (11–29 cases): per-type figures have wide uncertainty.
6. Passenger baggage is not modelled. The repeated-relief logic transfers directly to a baggage module (roadmap).

## 8. Version history

| Version | Data | Scan model concealment IoU | Full-model AUC | Budget for 90% @ 2% | Note |
|---|---|---|---|---|---|
| v1 | 4 irregularity types, 8 goods | 0.886 | 0.993 | 1.8% | rules-only baseline matched the ML ranker: data too easy |
| **v2** | + personal effects, HS misclassification, duty | 0.854 | 0.985 | 3.9% | harder, more realistic; ML ranker clearly beats rules (26.8%) |
