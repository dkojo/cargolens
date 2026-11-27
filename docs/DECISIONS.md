# Decision log

Each significant choice is recorded with its reasoning, so that reviewers (and the dissertation)
can see *why* the system is built the way it is. New decisions are appended; superseded ones
are marked rather than deleted.

---

### D-001: Fully synthetic data (27 Nov 2026)
**Decision:** Generate all scans, declarations and trader records synthetically.
**Why:** Real cargo X-ray images and manifests are restricted, and public datasets (e.g.
SIXray, GDXray) cover baggage, not containers. Synthetic data needs no data-sharing approvals
and gives *exact* ground truth (what is really inside, where the concealment is), which real
data rarely does.
**Trade-off:** Results are an upper bound on real-world performance and must be presented
that way. Moving to real data is the main item on the post-PoC roadmap.

### D-002: Physics-based scan simulation instead of drawn pictures (27 Nov 2026)
**Decision:** Simulate transmission X-ray physics (Beer-Lambert, areal density, photon
noise, saturation, calibration drift, material dependence) rather than drawing images.
**Why:** It makes the scan *quantitatively* meaningful. The same physics lets the system
estimate cargo weight from the scan alone. That is an explainable check an officer can
follow without trusting a black box, and it ties the PoC to how real MeV scanners work.

### D-003: Fictional countries, ports and companies (27 Nov 2026)
**Decision:** Every country, port, trader and container prefix is invented.
**Why:** Assigning made-up risk levels to real countries would encode an arbitrary, and
potentially discriminatory, bias into the model and the dissertation figures.

### D-004: Hidden risk structure, observable proxies only (27 Nov 2026)
**Decision:** Shippers carry a latent risk propensity. The models see only noisy observable
proxies (years trading, AEO status, prior inspections and findings, route).
**Why:** This mirrors reality, where intent is never observed directly, and it lets us test
whether the risk model recovers the true drivers.

### D-005: Explainability as a requirement, not an add-on (27 Nov 2026)
**Decision:** Every flag must come with (a) a plain-language reason code, (b) the evidence
(numbers or image regions), and (c) for ML components, an attribution (heatmap / SHAP).
Physics and rule checks are kept separate from ML scores so officers can see which is which.
**Why:** The project owner requires a very explainable system. Officers must be able to
justify an inspection decision, and decision support for officials should be auditable.

### D-006: Over-represented irregularities, re-weighted for economics (27 Nov 2026)
**Decision:** 20% of synthetic shipments are irregular, far more than the real-world rate
(typically low single-digit percent).
**Why:** Models need enough positive examples to learn from. Cost-effectiveness figures are
re-weighted to realistic prevalence, with a sensitivity analysis across several assumed
rates, so the economics are not flattered by the training mix.

### D-007: Chronological train / validation / test split (27 Nov 2026)
**Decision:** Split by arrival date (70/15/15), not at random.
**Why:** A deployed system always predicts the future from the past. A random split would leak
information and overstate performance.

### D-008: React web app instead of Streamlit for the UI (27 Nov 2026)
**Decision:** Build the officer interface as a React + TypeScript app (Vite, Tailwind) over a
FastAPI backend. This supersedes the earlier "Streamlit for speed" suggestion.
**Why:** The owner requires a polished, well-designed UI. Streamlit is quick but limits
layout, interaction (scan zoom/pan, heatmap toggles) and visual quality.

### D-009: AWS, private by default (27 Nov 2026)
**Decision:** Deploy to AWS with no public data exposure. Access will be restricted (login +
role-based access, network restriction where possible). Local git only: no remote repository.
**Why:** The owner's instruction that nothing is made public yet. Security patterns are also
part of what the PoC demonstrates.

### D-010: Physics weight check kept honest (27 Nov 2026)
**Decision:** The scan-only weight estimator assumes one attenuation coefficient and does not
know the per-scan calibration drift. It therefore carries about 6% error on clean loads, and
it under-reads dense saturated cargo (it reports the saturated fraction as a caveat).
**Why:** A perfect estimator would make weight fraud trivially detectable and overstate the
system. Realistic error forces the mismatch engine to use tolerances, as a real one would.

### D-011: Segmentation model rather than a whole-image classifier (27 Nov 2026)
**Decision:** The scan model is a compact U-Net (about 1.9 M parameters) that labels every pixel
as air, container, one of 8 goods types, or concealment.
**Why:** The output is itself spatial evidence. It shows *where* the model sees electronics or
a hidden object, so the explanation is the prediction rather than a post-hoc saliency map
(e.g. Grad-CAM), which can be unfaithful. It also gives goods proportions by mass (combined
with physics), which can be compared directly with declared weights per line.

### D-012: Cross-fitting the scan model for risk-model training (27 Nov 2026)
**Decision:** Two half-models (fold A, fold B) each analyse the half of the training scans
they did not see. Those out-of-sample outputs train the risk ranker. A third model trained on
all training scans analyses validation, test and live shipments.
**Why:** If the ranker learned from predictions on scans the scan model had memorised, it
would over-trust scan evidence and perform worse in reality than in evaluation.

### D-013: Monotone constraints on the risk model (27 Nov 2026)
**Decision:** XGBoost is constrained so that stronger evidence (higher weight excess, larger
undeclared share, higher concealment probability, higher past finding rate) can never *lower*
the risk score, and trusted-trader status can never raise it.
**Why:** Unconstrained models can learn quirky reversals from noise. Monotonicity keeps the
model consistent with officer intuition and easier to defend in an audit, at little or no
cost in accuracy.

### D-014: fp32 training on the local GPU (27 Nov 2026)
**Decision:** Mixed precision (fp16) is disabled for local training.
**Why:** On the GTX 1650 (16-series) it produced NaN losses and ran about 3x slower. In fp32 an
epoch takes about 47 s. Mixed precision can be re-enabled on RTX or cloud GPUs (`USE_AMP`).

### D-015: Rule thresholds tuned on validation only (27 Nov 2026)
**Decision:** Mismatch-engine thresholds (e.g. 15% undeclared share, 0.5 concealment
probability, 2.5-sigma weight excess) are fixed in code and justified on the validation split.
The test split is used once, for the final report.
**Why:** Tuning on the test set would overstate performance in the dissertation.
