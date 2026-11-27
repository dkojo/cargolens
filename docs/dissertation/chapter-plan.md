# Dissertation chapter plan

**Title:** *Cost-Effectiveness and Operational Efficiency of Virtualized Surveillance Systems in Border
Management: A Comprehensive Analysis of Technological Integration and Economic Impact*

This plan maps each chapter to the evidence already produced in this repository, so every claim has
a source you can point to. References are in [references.md](references.md). Results are in
[../evaluation.md](../evaluation.md) and [../models.md](../models.md).

Word shares assume a typical dissertation; scale them to your word limit.

---

## Framing in one paragraph

Ports increasingly scan every container (non-intrusive inspection), but officers can open only a
few, and image interpretation is a bottleneck. "Virtualised surveillance" moves the inspection
decision into software. Scans and declarations are analysed centrally, in the cloud, and only the
containers that matter are opened. This dissertation builds such a system (CargoLens) as a design
science artefact. It evaluates whether integrating image analysis with declaration and trader data
improves detection, efficiency and cost-effectiveness over current manifest-based targeting, and
how it can be made explainable, accountable and secure enough for border use.

## Research questions

| # | Question | Answered by |
|---|---|---|
| **RQ1** (technological integration) | Does integrating automated scan analysis with declaration and trader/route data identify irregular shipments more effectively than declaration/context-based targeting alone? | Evaluation §1, §4 (Fig. 1, Fig. 4); models.md §3–4 |
| **RQ2** (operational efficiency) | How does it change inspection load, hit rate, officer screening time and the burden on compliant traders? | Evaluation §2–3 |
| **RQ3** (economic impact) | Under what irregularity rates and cost assumptions is it cost-effective, and which assumptions drive the result? | Evaluation §2, §5 (Fig. 2, 3, 5) |
| **RQ4** (governance) | How can such a system be made explainable, accountable and secure enough for operational border use? | models.md §6; security.md; DECISIONS; the app |

Optionally, state hypotheses (e.g. *H1: the integrated system needs fewer inspections than
context-only targeting to reach 90% detection*) and report them as supported or not supported in Ch. 6.

---

## Chapter 1: Introduction (~8%)

1. **Background:** container trade volumes, the role of NII scanning, limited inspection capacity.
   Use [McLinden et al. 2011], [GAO 2009].
2. **Problem statement:** *your first-hand gap from examining cargo*. Scans and declarations are
   compared by eye, under time pressure, and some patterns (repeated "personal" laptops, look-alike
   goods, HS misclassification) are easy to miss. A short, anonymised vignette from your experience
   is powerful here.
3. **Aim and objectives** (one per research question).
4. **Research questions** (table above).
5. **Contribution:** (a) an integrated, explainable artefact combining image segmentation, physics,
   rules and learned risk ranking; (b) an evaluation that reports *economic and operational* metrics,
   not only ML accuracy; (c) a robustness (stress) test and a sensitivity analysis; (d) design patterns
   for accountable border AI.
6. **Scope and limitations:** synthetic data, single scanner type, 40 ft containers, PoC deployment.
7. **Structure of the dissertation.**

## Chapter 2: Literature review (~20%)

| Section | Content | Key sources |
|---|---|---|
| 2.1 Border and customs risk management | Risk-based selectivity as the core of modern customs; trade facilitation vs control | McLinden et al. 2011; WCO SAFE 2021 / RM Compendium; Laporte 2011 |
| 2.2 NII and the 100%-scanning debate | Capacity, congestion and cost; screening vs full inspection; adaptive adversaries | GAO 2009; Bakshi, Flynn & Gans 2011; Wein et al. 2006 |
| 2.3 Automated cargo X-ray analysis | Threat detection vs **automated contents verification**; deep learning on cargo scans; manifest verification; synthetic and projected training data | Rogers et al. 2017 (review); Jaccard et al. 2017; Tuszynski et al. 2013; Rogers et al. 2016 (TIP); Ronneberger et al. 2015 |
| 2.4 Data-driven fraud detection | Statistical and ML targeting on declarations; revenue-aware ranking; human-in-the-loop learning; HS classification | Laporte 2011; Kim et al. 2020 (DATE); Kim et al. 2023; HS-classification works |
| 2.5 Explainability and accountability | Interpretable vs post-hoc explanation; SHAP; rights and oversight in border tech | Rudin 2019; Lundberg & Lee 2017; Lundberg et al. 2020; Molnar 2020 |
| 2.6 Economics of delay and inspection | Time as a trade barrier; cost of inspections to compliant trade | Hummels & Schaur 2013; Bakshi et al. 2011 |
| 2.7 **Research gap** | Image-based contents verification and declaration-based risk targeting are studied *separately*, and rarely evaluated in operational and economic terms with explainability built in. That is the gap this work fills. | Synthesis |

## Chapter 3: Methodology (~15%)

1. **Research approach:** design science research [Hevner et al. 2004], following the six steps of
   [Peffers et al. 2007]. Map them to the project: problem identification (Ch. 1) → objectives (RQs)
   → design and development (Phases 1–4) → demonstration (officer app, AWS) → evaluation (Phase 5)
   → communication (this dissertation).
2. **Why synthetic data:** access restrictions; exact ground truth; precedent in threat image
   projection [Rogers et al. 2016]. See DECISIONS D-001.
3. **The simulation:** physics-based scan generation (D-002), goods categories, six irregularity
   types *derived from field experience* (D-016), fictional countries and traders (D-003), hidden risk
   structure (D-004), fictional tariff (D-017). Cite [data-generation.md](../data-generation.md).
4. **System components:** declaration parser, physics weight check, U-Net segmentation, mismatch
   engine, XGBoost risk ranker with monotone constraints and TreeSHAP.
5. **Evaluation design:**
   - chronological train/validation/test split (D-007), with cross-fitting (D-012)
   - ablation: random, trader/route, rules-only, scan + paper, full
   - re-weighting to realistic irregularity rates (D-006)
   - **stress test without retraining** (D-024)
   - bootstrap confidence intervals; cost model with placeholders and sensitivity (D-025)
6. **Ethics:** no real personal or commercial data; fictional entities; human in the loop;
   security by design.
7. **Validity threats** (preview of Ch. 6): synthetic realism, placeholder costs, single site.

## Chapter 4: System design and implementation (~15%)

Present CargoLens as the artefact. Keep code out of the text; use diagrams and screenshots.

1. **Architecture:** inference tier vs serving tier (D-021). Diagram: [deployment.md](../deployment.md).
2. **Virtualised surveillance in practice:** cloud-hosted analysis, centralised image review,
   remote access, scalability. This links directly to the title.
3. **Explainability by design:** goods map *as* the explanation; reason cards with source labels
   (physics / rules / AI); weight check independent of AI; exact SHAP factors; monotone constraints.
   Screenshots from the app.
4. **Officer workflow:** risk queue → evidence → decision → audit (screenshots).
5. **Security and accountability:** STRIDE summary, hash-chained audit trail, private AWS deployment.
   Cite [security.md](../security.md).
6. **Engineering quality:** tests (45), reproducibility (seeds, one-command evaluation), decision log.

## Chapter 5: Results (~22%)

Report each result with its figure or table, then interpret briefly; save the full discussion for Ch. 6.

| Section | Result | Source |
|---|---|---|
| 5.1 Scan model | Goods mIoU 0.99, concealment IoU 0.85 (validation) | models.md §2 |
| 5.2 Explanation accuracy | Right reason fires: 100% misdeclared, 100% undeclared, 91% personal-effects abuse, 88% weight, 86% concealment; false alarms ≤1.5% | models.md §3 |
| 5.3 Targeting (RQ1) | At a 5% budget: CargoLens 92% caught vs 31% trader/route vs 5% random; 90% detection needs 3.9% vs 68% of containers | Evaluation §1, §3, Fig. 1 |
| 5.4 Operational efficiency (RQ2) | Hit rate 37% vs 12%; officer screening hours 2,500 vs 6,667/yr (placeholder times). To reach 90% detection: **17× fewer containers opened (31× fewer honest ones)** on standard data, **~2.7× fewer** on stress data | Evaluation §2–3 |
| 5.5 Economics (RQ3) | Cost per detection $1,483 vs $4,487; net benefit across irregularity rates; break-even system cost | Evaluation §2, §5, Fig. 2–3 |
| 5.6 Robustness | Stress test: 92% → 66% caught at a 5% budget; weight fraud and concealment drop to ~60%; still well above trader/route (37%) | Evaluation §4, Fig. 4 |
| 5.7 Sensitivity | Conclusions driven by volume, irregularity rate and revenue per detection; inspection cost neutral at a fixed budget | Evaluation §5, Fig. 5 |
| 5.8 Case studies | 3–4 shipments shown in the app (misdeclaration, concealment, personal-effects abuse, a miss) | App screenshots; demo IDs in the demo script |

**Always state** which numbers are robust (detection, hit rate: no cost assumptions involved) and
which are placeholder-dependent (all money).

## Chapter 6: Discussion (~13%)

1. **Answer each RQ** in turn, with the key number and its range (standard to stress).
2. **Relate to the literature:**
   - Confirms "inspecting less to inspect better" [Laporte 2011], with image evidence on top.
   - Operationalises the screening model of [Bakshi et al. 2011]: scan all, analyse all, open few.
   - Extends automated contents verification [Rogers et al. 2017; Tuszynski et al. 2013] with
     declaration-aware reasoning and economic evaluation.
   - Complements declaration-only ML [Kim et al. 2020]: the ablation shows what images add.
   - Implements [Rudin 2019]'s call for interpretable decision support.
3. **What imaging cannot do:** HS misclassification with a matched description is invisible in the
   scan and caught only through context. This is an argument for combining NII with intelligence and
   post-clearance audit, not replacing them.
4. **Memory across trips:** the repeated personal-effects pattern, where a single scan is innocent and
   only history reveals abuse. This contribution comes from your field experience.
5. **Practical implications:** procurement (analytics as a service on existing scanners), staffing
   (officer time freed for examination), trade facilitation (fewer pointless inspections).
6. **Governance:** human-in-the-loop, auditability, false alarms (show two honest examples), adaptive
   smugglers [Wein et al. 2006], rights concerns [Molnar 2020].
7. **Threats to validity:** synthetic data (upper bound) bracketed by the stress test; placeholder
   costs bracketed by sensitivity; one simulated port; no adaptive adversary; small per-type samples.

## Chapter 7: Conclusion and recommendations (~7%)

- Summary of findings against the aim.
- **Recommendations for border agencies:** pilot on historical scans and declarations; start with
  the physics weight check and rules (transparent, cheap); add learned ranking once outcomes feed back.
- **Future work:** real-data validation; replace cost placeholders with agency figures; dual-energy
  material discrimination; text-model HS classification; passenger-baggage module (repeat-relief
  logic); active learning from officer decisions [Kim et al. 2023]; adaptive-adversary testing.

## Appendices

A. Decision log (DECISIONS.md) · B. Security threat model (security.md) · C. Model card (models.md)
· D. Data generation (data-generation.md) · E. Full evaluation tables (evaluation.md) · F. App
screenshots · G. Repository access statement (private repository; available to examiners on request).

---

## Claims you can and cannot make

| You **can** claim | You **cannot** claim (yet) |
|---|---|
| The method works end to end and is explainable by design | Any accuracy figure transfers to real cargo |
| Integrated targeting beats context-only targeting by a wide margin on both standard and harder synthetic data | Specific revenue or savings figures for a real agency |
| The relative ranking of strategies holds across irregularity rates and cost assumptions | That inspection costs are $X (they are placeholders until sourced) |
| Some fraud (matched-description misclassification) is invisible to imaging | That the system is ready for operational deployment |
| A secure, private cloud deployment is feasible at low cost (~$21/month for the PoC) | That the threat model has been independently penetration-tested |
