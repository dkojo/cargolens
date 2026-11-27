# Project plan

**Deadline:** proof of concept due **13 January 2027**. Plan written 27 November 2026, about 6.5 weeks.
**Roles:** Claude builds; the project owner reviews every step. New suggestions are welcome at any point.
**Principles:** every output must be explainable, everything stays private, and the UI must be polished.

## What the PoC must demonstrate

For each arriving container, given its **X-ray scan** and its **declaration**:

1. **See:** estimate what the scan shows (goods type per region, package count, weight from physics).
2. **Compare:** check that against what was declared (HS code, description, packages, weight, value).
3. **Flag:** raise specific, explained mismatch flags (e.g. *"declared furniture; scan shows
   dense repeating components typical of electronics"*, *"scan weight 38% above declared"*).
4. **Rank:** combine the flags with trader and route context into one risk score, and sort the queue.
5. **Support the officer:** show the scan with a heatmap, the reasons, and Clear / Inspect /
   Finding buttons that feed back into the system.
6. **Measure:** quantify detection rate, hit rate, inspection load and cost per detection against
   current-practice baselines. This is the evidence base for the dissertation.

## Architecture (target)

```
            ┌───────────────────────────── AWS (private) ─────────────────────────────┐
 Scan + ──▶ │  Ingest API ──▶ Scan analysis (CNN) ──┐                                   │
 declaration│      │          Physics weight check ─┼─▶ Mismatch engine ─▶ Risk ranker  │
            │      └────────▶ Declaration parser ───┘        (rules + ML)    (XGBoost)  │
            │                                                     │                    │
            │                 PostgreSQL (encrypted) ◀── audit log ┤                    │
            │                                                     ▼                    │
            │          Officer web app (React)  ◀── explanations, heatmaps, reasons    │
            └───────────────────────────────────────────────────────────────────────────┘
```

## Phases and timeline

| # | Dates (2026–27) | Phase | Deliverables |
|---|---|---|---|
| 1 | 27 Nov – 3 Dec | **Foundations + synthetic data** ✅ | Repo, plan, decision log, generator, 4,000-shipment dataset, tests |
| 2 | 4 Dec – 17 Dec | **Models + explainability** ✅ (done early, 27 Nov) | (a) physics weight check; (b) declaration parser; (c) scan model: goods-type segmentation + anomaly detection on GPU; (d) mismatch engine with reason codes; (e) risk ranker (XGBoost) with SHAP explanations; (f) model cards |
| 3 | 11 Dec – 28 Dec | **Backend + officer app** ✅ (built 27 Nov) | FastAPI service, PostgreSQL schema, React + TypeScript web app: risk queue, shipment detail (scan viewer with heatmap overlay, declaration vs. scan comparison, reason cards), decision buttons, supervisor dashboard |
| 4 | 29 Dec – 5 Jan | **Security + AWS** ✅ (built 27 Nov) | Login + role-based access (officer / supervisor / auditor), encryption at rest and in transit, tamper-evident audit log, Docker images, private AWS deployment (no public data buckets; access restricted) |
| 5 | 3 Jan – 10 Jan | **Evaluation + economics** ✅ (done 27 Nov) | Test-set results, baselines (random and rule-based selection), detection-vs-inspection-load curves, cost-per-detection model at realistic prevalence, sensitivity analysis |
| — | 11 Jan – 13 Jan | **Buffer + hand-in** | Final write-up, demo walkthrough, rehearsal |

Phases 2/3 and 4/5 overlap on purpose: the UI can start against stub outputs while models train.
The Christmas period is planned as lighter time.

## Evaluation metrics (what goes into the dissertation)

| Metric | Question it answers |
|---|---|
| Detection rate (recall) at a fixed inspection budget | If officers can inspect X% of containers, what share of irregular ones do they catch? |
| Hit rate (precision) of inspections | How many physical inspections find something? |
| Inspection load for 90% detection | How much cargo must be opened to catch 90%? |
| Officer time per shipment | Screening time with vs. without decision support |
| Cost per detection | Inspection + screening cost ÷ detections, at realistic prevalence |
| Localisation accuracy | Does the heatmap point at the actual concealment? (synthetic boxes make this measurable) |
| Per-type performance | Which irregularity types the system catches well or poorly |

## Open questions / suggestions log

- ✅ Done (v2): personal-effects abuse incl. repeated small quantities; HS misclassification; duty/revenue at stake (owner feedback)
- Passenger-baggage module reusing the repeated-relief logic (post-PoC roadmap)
- ✅ Stress-test dataset and evaluation done (docs/evaluation.md)
- Replace cost placeholders with sourced figures (owner's agency data / literature), then re-run the evaluation
- Package-count estimation from the scan, so declared package counts can be checked
- *(add new ideas here as they come up during review)*
