# Model card: CargoLens Phase 2 models

Evaluated 27 Nov 2026 on the held-out **test split** (600 shipments, the last 15% by arrival
date, 19.7% irregular). The test split was used once, after all choices were fixed on validation.

> **Read this first: these are upper-bound results.** The data is synthetic and its scan
> signatures are cleaner than real cargo images. The numbers show that the *method* works
> end to end. They do **not** predict real-world accuracy. See "Limitations" and the
> suggested stress test below.

## 1. Components

| Component | Type | Trained on | Output |
|---|---|---|---|
| Declaration parser | rules + goods catalog | — | declared goods, value/kg check, "unusual for shipper" |
| Weight check | physics (Beer-Lambert) | uncertainty measured on 2,076 clean train scans | scan weight, z-score vs declared |
| Scan model | U-Net, 1.9 M params | 2,800 train scans (+2 cross-fit halves) | per-pixel goods type and concealment probability |
| Mismatch engine | rules over the above | thresholds set on validation | reason cards with evidence and image regions |
| Risk ranker | XGBoost (monotone), TreeSHAP | out-of-fold evidence for 2,800 train shipments | 0–100 score, band, top factors |

## 2. Scan model (validation split, 600 scans)

| Model | Best epoch | Goods mIoU (8 classes) | Concealment IoU |
|---|---|---|---|
| full (deployed) | 21 / 25 | 0.991 | 0.886 |
| fold A (cross-fit) | 24 / 25 | 0.990 | 0.852 |
| fold B (cross-fit) | 25 / 25 | 0.993 | 0.822 |

Training: about 20 min per model on a GTX 1650 (fp32, AdamW, one-cycle LR, weighted cross-entropy
plus batch-pooled dice for concealment, concealment scans oversampled 4×).

**Lesson recorded:** the first run never predicted concealment (IoU 0 after 10 epochs). The
cause was a per-image dice loss that rewarded predicting nothing on the 94% of scans without
concealment. Pooling the dice loss over the batch and oversampling fixed it (IoU 0.28 by epoch 2).

## 3. Does the right reason fire? (test split)

| Irregularity type | Expected flag | Fires |
|---|---|---|
| Misdeclared goods | Goods mismatch | **100%** |
| Under-declared weight | Cargo heavier than declared | **93%** |
| Undeclared items | Undeclared goods / weight excess | **96%** |
| Concealment | Possible concealment | **84%**: false wall 5/5, dense block 7/8, organic packets 15/19 |

False alarms on the 482 clean test shipments: weight excess 1.0%; every other flag type 0%.

Hardest case: **organic packets hidden among electronics cartons**, which have similar density.
Even when the heatmap misses them, weaker signals (low declared value, a weight gap just under
the flag threshold) can still lift the shipment into the medium risk band. Example: `CL-003413`.

## 4. Risk ranking: targeting performance (test split)

**Inspection budget** = share of containers officers physically examine.

| Ranking method | AUC | Detection @ 5% budget, 2% prevalence | Hit rate there | Budget for 90% detection, 2% prevalence |
|---|---|---|---|---|
| Random selection | 0.44* | ~5% | ~2% | ~95% |
| Context only (trader + route) | 0.767 | 33.9% | 13.7% | 62.0% |
| Rules only (flag count) | 0.973 | 94.9% | 38.4% | 1.8% |
| Scan + paper (no context) | 0.989 | — | — | 1.8% |
| **Full model** | **0.993** | **97.5%** | **39.0%** | **1.8%** |

\*Random scores vary with the sample; the expected AUC is 0.5.

At the native 20% prevalence, a 10% budget can catch at most 50.8% of irregulars (there are
more of them than inspections). All scan-based methods reach that ceiling.

**What this means for the dissertation.** Context-only targeting, which is broadly how
manifest-based risk systems work, needs to inspect about 62% of containers to catch 90% of
irregular ones in this simulation. Adding scan-vs-declaration comparison brings that to about
1.8%. That gap is the operational-efficiency argument. The **size** of the gap is inflated by
clean synthetic data, so the stress test below is required before quoting any figure.

**Where the risk model's value shows:** the full model and the rules-only baseline perform
about the same here, because each synthetic irregularity usually triggers a clear flag. The
ranker matters when evidence is weak or mixed (Section 3, hardest case). Its value should grow
on harder data.

Top risk features by total gain: weight z-score, undeclared share, concealment probability,
declared-goods share, concealment area, shipper's past finding rate.

## 5. Explainability

- Every flag carries a plain-language explanation, its source (physics / rules / ML), numeric
  evidence, and image regions where relevant (enforced by tests).
- The goods map *is* the model's prediction. No post-hoc saliency method is used.
- Risk scores come with exact additive TreeSHAP contributions. One-hot groups (origin, route)
  are merged into one readable line each.
- Monotone constraints: more evidence can never lower risk; trusted-trader status can never raise it.
- Risk bands: **high** = riskiest 10% of validation shipments, **medium** = next 15%.

## 6. Limitations

1. Synthetic data: clean textures, a single scanner, 40 ft containers only, no adversarial adaptation.
2. Single-energy physics: no organic/metal discrimination.
3. Package counts are not yet estimated from the image (declared counts are not checked).
4. Probabilities are calibrated to the 20% training mix. Under realistic prevalence the
   *ranking* holds, but raw probabilities read high. Bands (percentiles) are used for that reason.
5. Small test set (600; 118 irregular): per-type figures have wide uncertainty, e.g. concealment n=32.

## 7. Suggested next step: stress-test dataset ("hard mode")

Generate a second dataset with subtler irregularities to find where the system breaks:
- concealments with density close to the host goods
- smaller weight under-declaration (85–95%)
- misdeclaration between goods with similar signatures
- cluttered mixed loads
- stronger scanner noise and drift

Report results on both datasets. That gives the dissertation a defensible range, not one optimistic number.
