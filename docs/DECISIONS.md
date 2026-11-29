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

### D-016: Field-experience patterns added to the data, v2 (27 Nov 2026)
**Decision:** Following the project owner's examination experience, dataset v2 adds:
(1) a *personal effects / household goods* category under duty relief, with private importers;
(2) a *commercial goods in personal effects* irregularity, in two forms: large blocks of
identical packages, and small repeated quantities (e.g. one or two laptops per trip) by
importers who claim the relief again and again; (3) *HS misclassification* into a lower-duty
code, either with an honest description (code and description contradict) or with the
description changed to match the false code.
**Why:** These are frequent, real patterns that v1 did not represent. The small-quantity case
cannot be seen in any single scan, because identical-looking items pass as personal
belongings. What a system adds over an officer is **memory across trips**. That makes it a
good demonstration of where data-driven targeting adds value, and where it does not.
**Detection logic:** see D-018.

### D-017: Fictional tariff with duty rates per HS line (27 Nov 2026)
**Decision:** Each HS line carries a fictional duty rate. Each shipment records the true duty
(on what is really inside) and the declared duty, so **revenue at stake** is known exactly.
**Why:** Revenue recovered per inspection is a core cost-effectiveness metric for the
dissertation. Misclassification only makes sense with a duty incentive.

### D-018: Personal effects judged differently from commercial imports (27 Nov 2026)
**Decision:** For personal-effects declarations, small amounts of any goods are normal. The
engine instead asks whether there is a **commercial quantity**: 12 or more identical packages,
or 30% or more of the load in commercial goods. Repeated relief claims (3 or more in 12
months) are a rules flag. Electronics seen again in a frequent claimant's personal effects
raise a combined *repeat relief pattern* flag.
**Why:** Applying commercial rules would flag every honest household move that includes a TV.

### D-019: Validated, colour-blind-safe palette; status colours reserved (27 Nov 2026)
**Decision:** Goods categories use a validated 8-slot categorical palette in fixed order, with
personal effects in neutral grey. The first palette failed colour-blindness and contrast
checks. Risk bands and severities use a separate, reserved status palette, always with an
icon and a text label. Concealment is shown in critical red **with a hatch texture**. The
heatmap is a single hue whose opacity encodes probability.
**Why:** Officers must never misread a category or a warning because of colour vision or a
poor display. Colour never carries meaning alone.

### D-020: Officer app architecture (27 Nov 2026)
**Decision:** FastAPI + SQLAlchemy backend (SQLite locally, PostgreSQL on AWS via one env var)
and a React + TypeScript + Tailwind frontend with fonts bundled locally, so no external CDNs are
used. Sessions use an httpOnly, SameSite=Strict cookie. Every view and decision is written to a
**hash-chained audit log**. Ground truth sits in a separate table and is read only to produce
clearly labelled *simulated inspection outcomes*.
**Why:** Privacy (no third-party requests), security (no tokens readable by scripts),
accountability (tamper-evident record), and a demo that can show real hit rates without ever
letting ground truth influence a ranking.

### D-021: Separate the inference tier from the serving tier (27 Nov 2026)
**Decision:** Scan and risk models run as a batch job on the GPU workstation (`cargolens.api.bundle`).
The job exports a checksummed bundle of analyses and rendered scan layers. The cloud web service
loads that bundle (`cargolens.api.loader`) and serves it; it contains no ML libraries and no model weights.
**Why:** It mirrors how scanner-side inference and agency systems are usually split. It makes
the cloud host small (a 292 MB image; a t3.small instead of a GPU instance), cheaper (about $21 a
month) and safer (less code, no model files to steal). In production the batch job becomes an
inference service next to the scanners.

### D-022: Private single-host AWS deployment with Terraform (27 Nov 2026)
**Decision:** One EC2 host running Caddy (HTTPS) → API → PostgreSQL in Docker. HTTPS is allowed
only from listed IP addresses; port 80 is open only for the certificate challenge. There is no SSH
(Session Manager instead). Storage is encrypted (EBS, S3, ECR), secrets live in SSM, the instance
role has least privilege, IMDSv2 uses hop limit 1, and EBS is snapshotted daily. Everything is
defined in Terraform.
**Why:** It meets the owner's requirement that nothing is public. The infrastructure is
reproducible and reviewable as code, and costs a fraction of a load-balanced, multi-AZ design. The
production-grade upgrades are listed in docs/security.md §4. A redeploy script updates the app in
place, so decisions and the audit trail survive releases.

### D-023: Security hardening of the app (27 Nov 2026)
**Decision:** Login throttling, audited logins and failed logins, logout revocation (token
denylist), a CSRF header, a strict CSP (no inline scripts, no data: fonts), HSTS and Secure cookies
in production, API docs hidden in production, strict ID validation, and explicit 404s for unknown
API paths. The container is non-root, read-only and capability-free, and the database sits on an
internal network.
**Why:** See the threat model in docs/security.md. Each control is covered by a test or a smoke check.

### D-024: Stress test evaluated WITHOUT retraining (27 Nov 2026)
**Decision:** A second dataset (1,500 shipments, seed 777) makes fraud subtler and scans worse:
concealments at 55% density and 70% size, under-declaration of only 7–20%, front-loaded
misdeclarations, 85% of misclassifications with a matching description, 65% of personal-effects
abuse in small quantities, 2× detector noise, 2× calibration drift and more mixed loads. The v2
models are applied to it as they are.
**Why:** Real deployments meet data that is messier than their training data. Measuring the drop
on unseen, harder data gives the dissertation a defensible range (standard = optimistic anchor,
stress = conservative anchor) instead of one flattering number. Retraining on it would hide the effect.

### D-025: Cost model with labelled placeholders and robust revenue credit (27 Nov 2026)
**Decision:** Strategies are compared per year for a port of 100,000 containers. Every money and
time input is an explicit placeholder with a note (docs/evaluation.md §6), and a ±50% tornado shows
which inputs matter. Revenue per detection is the **winsorised mean of the irregularity type**
(capped at the 95th percentile), not the raw value of each caught shipment. Prohibited-goods
seizures are counted, not priced.
**Why:** Raw revenue at risk is extremely skewed (one misclassified cigarette consignment ≈ $0.9M),
so crediting raw values let random selection look profitable by luck. Type-level credit rewards
*which kinds* of fraud a strategy catches. Leaving seizures unpriced keeps the economic case
conservative. Detection and hit-rate results do not depend on any placeholder.

### D-026: One-command, regenerable evaluation (27 Nov 2026)
**Decision:** `python -m cargolens.evaluation.run` produces every table, figure (PNG + SVG, validated
palette) and the results chapter `docs/evaluation.md` from the saved models and data. Bootstrap
intervals (400 resamples) accompany the key metrics.
**Why:** Every number in the dissertation can be traced to code and re-created exactly, and updated
in one step when the placeholders are replaced with sourced figures.

### D-027: Serialise audit-chain writes (28 Nov 2026, final review)
**Decision:** Every audit append takes a Postgres transaction-scoped advisory lock (held until
commit); development SQLite uses a process lock. Decisions also take a row lock on the shipment.
**Why:** The final review found that two simultaneous requests could read the same "last" entry and
both chain onto it. Verification then reported tampering that never happened. A local load test
reproduced it on the old image (200 concurrent views: chain "broken" at entry 15) and confirmed the
fix (3 × 200 concurrent views: 606 entries, chain valid). A tamper-evidence feature that raises
false alarms would undermine trust in the very record it protects.

### D-028: CI pipeline with the dkmwebapp supply-chain checks; signed images on GHCR (28 Nov 2026)
**Decision:** A GitHub Actions workflow runs tests, Gitleaks, Trivy (image and IaC), Syft SBOM and keyless
Cosign signing, matching the dkmwebapp pipeline. Signed images go to GitHub Container Registry for now.
The runtime image drops pip after installing dependencies and applies Debian security updates.
**Why:** First step of Phase 6 (deployment on the dkmwebapp platform). GHCR needs only the repository's
own token, so this step changes no cloud infrastructure; the move to the platform's registry belongs with
the EKS step. Removing pip cleared five HIGH findings (bundled urllib3, msgpack, setuptools) that the app
never uses. Two IaC findings are accepted with reasons in `.trivyignore` (open egress, AWS-managed keys).
SonarQube Cloud's quality gate then failed the pull request (security rating C) because dependencies were
installed unverified and with install scripts enabled. Rather than suppress it, Python packages now come
from hash-locked files as wheels only (`requirements-api.lock`, `requirements-ci.lock`) and npm runs with
`--ignore-scripts`; CI no longer installs the project in editable mode (pytest imports it from the checkout).

### D-029: CargoLens as a second tenant on the dkmwebapp EKS platform (28 Nov 2026)
**Decision:** Argo CD on the dkmwebapp platform deploys CargoLens from this repository's Helm chart
(`deploy/helm`), pinned to the digest that CI signed and committed. Kyverno admits only
`ghcr.io/dkojo/cargolens@sha256:...` images signed by this repository's `ci.yml` on `main`. The images stay on
GHCR rather than the platform's ECR. The data bundle is a SHA-256-pinned archive in CargoLens's existing private
S3 bucket, read through EKS Pod Identity. PostgreSQL is a session-scoped RDS instance. Secrets come from AWS
Secrets Manager through External Secrets. The app keeps its own ALB and WAF, limited to approved IPs.
**Why:** It reuses the platform's controls (GitOps, admission, Pod Security `restricted`, Pod Identity, External
Secrets, WAF) unchanged instead of inventing new ones; the namespace gets the same two image rules as `dkm`.
GHCR is public and anonymous to read, so neither CI nor Kyverno needs cross-account registry credentials.
Publishing the data publicly (for example as a release asset) was rejected: it stays private, like on EC2.
A separate ALB is needed because a WAF attaches to a whole ALB, and dkmwebapp's API must stay public while
CargoLens must not. Redeploys keep officers' decisions (the load Job runs with `--if-empty`); each new platform
session starts from a freshly loaded database. The EC2 deployment remains the always-on demo.
**Trade-offs:** Each pod downloads the 41 MB bundle at start (seconds; a shared volume would need EFS). The
login throttle is per pod, so two replicas allow up to twice the failed attempts before throttling; the WAF
rate limit still applies per IP.

### D-030: Risk models are versioned releases, gated and rolled out as canaries (29 Nov 2026)
**Decision:** A risk model release is a SHA-256-pinned file of scores, added beside the baseline in the shared
database. Argo Rollouts first runs a gate Job that compares it with the fixed baseline, then sends it 25% and 50% of
requests while Prometheus watches the canary pods. Pods refuse an unapproved or incomplete model. Decisions record
the model and score the officer saw. There is no load balancer stickiness.
**Why:** Loading new scores over the old ones would be an all-at-once change that no pod rollback can undo. A fixed
baseline, not the live model, is the reference so that small losses cannot add up over releases. The gate runs before
any pod because error rate and latency say nothing about ranking quality: a useless model answers just as quickly.
Stickiness was rejected because it outranks the weights, which would defeat rollback.
**Trade-offs:** During a canary one officer can see both models' scores (labelled on the page). The gate's thresholds
are judgements, fixed before any candidate was scored. Simulated ground truth makes the gate stronger than a real
one could be.
