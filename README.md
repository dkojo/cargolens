# CargoLens (working name)

**Proof of concept:** a secure cloud system that uses machine learning to compare cargo X-ray
scans with what was declared, flag mismatches, and rank shipments by risk, so officers can
focus on the cargo that matters.

Built to support the dissertation *"Cost-Effectiveness and Operational Efficiency of
Virtualized Surveillance Systems in Border Management: A Comprehensive Analysis of
Technological Integration and Economic Impact."*

> **Public repository.** The code, documentation and evaluation are open to read. The live demo deployment
> stays private (HTTPS from approved networks only), and no secrets or credentials are stored in this repository.
> All data is **fully synthetic**: every country, port, company and container is fictional.

## Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Foundations + synthetic data generator | ✅ done (v2 dataset: 4,000 shipments, 6 irregularity types) |
| 2 | Models: scan analysis, physics weight check, declaration parser, mismatch engine, risk ranker, explainability | ✅ done (see [docs/models.md](docs/models.md)) |
| 3 | Backend API + officer web app (designed UI) | ✅ built (see below) |
| 4 | Security hardening + private AWS deployment | ✅ deployed to AWS (private) ([docs/deployment.md](docs/deployment.md), [docs/security.md](docs/security.md)) |
| 5 | Evaluation + cost-effectiveness model for the dissertation | ✅ done ([docs/evaluation.md](docs/evaluation.md)) |
| 6 | Secure delivery on the [dkmwebapp platform](https://github.com/dkojo/dkmwebapp) | ✅ done: signed images, GitOps on EKS and canary releases of risk models (see [below](#secure-delivery-on-eks)) |

Dissertation support: [chapter plan](docs/dissertation/chapter-plan.md), [annotated references](docs/dissertation/references.md), [demo script](docs/presentation/demo-script.md).

See [docs/PLAN.md](docs/PLAN.md) for the full plan and timeline, [docs/DECISIONS.md](docs/DECISIONS.md)
for the reasoning behind each choice, and [docs/data-generation.md](docs/data-generation.md)
for how the synthetic data is made.

## Secure delivery on EKS

The EC2 demo is the always-on deployment. The same app also runs as a second tenant on
**[dkmwebapp](https://github.com/dkojo/dkmwebapp)**, an EKS GitOps platform that is created from Terraform and Git
for a work session and destroyed afterwards.

```mermaid
flowchart LR
  dev[git push to main] --> ci[GitHub Actions<br/>tests · Gitleaks · Trivy<br/>SBOM · Cosign]
  ci -->|signed image| ghcr[(GHCR)]
  ci -->|new digest| git[deploy/helm in Git]
  gpu[GPU workstation<br/>offline scoring] -->|risk release,<br/>SHA-256 pinned| s3[(private S3)]
  person[Reviewed commit:<br/>risk model version] --> git
  git --> argo[Argo CD]
  argo --> kyv{Kyverno<br/>signature check}
  ghcr -.-> kyv
  kyv --> gate{Model gate<br/>vs baseline}
  s3 -.-> gate
  gate --> canary[Argo Rollouts<br/>25 → 50 → 100%]
  prom[Prometheus] -. health .-> canary
  users[Officers] --> waf[AWS WAF<br/>approved IPs] --> alb[ALB + TLS] --> canary
  canary --> rds[(RDS PostgreSQL)]
```

| Layer | What it adds |
|---|---|
| CI | Secret scan, image and IaC scans, SBOM, keyless Cosign signature ([ci.yml](.github/workflows/ci.yml)) |
| GitOps | Argo CD deploys the digest committed in Git; Kyverno admits only images signed by this repository's CI on `main` |
| Canaries | A new risk model must pass a gate against the baseline, then earns traffic step by step while Prometheus watches it |
| Audit | The audit page names each model that was approved or rejected, the figures behind the verdict, and the model and score behind each decision |

**Measured on EKS, 29 Nov 2026:**

| Risk model | Result |
|---|---|
| r3, deliberately weak | Rejected by the gate 29 seconds after the push (AUC 0.740 against 0.985). No pod ever served it |
| r2, good | 25%, 50%, then 100% of requests in about 11 minutes; 19 of 19 readings passed for success rate and for latency; no failed requests |
| r4, broken on purpose after the gate | Aborted about 80 seconds after one of its scores was deleted; 10 requests failed (with an error, not a hidden shipment); then all traffic was back on r2 |
| Admission | Signed image admitted; unsigned image from the same repository and a foreign image refused (server-side dry run) |

These are operational checks on synthetic data, not dissertation results: those stay on the baseline model
([docs/evaluation.md](docs/evaluation.md)). The audit page's model details were added after that session, so they have been tested
locally and not on EKS. A canary with no traffic and a decision taken during a canary were also tested only locally.
[docs/deployment.md](docs/deployment.md) has the full record, including what went wrong.

| Piece | Where |
|---|---|
| Helm chart, production values, CI | this repository: [deploy/helm](deploy/helm), [.github/workflows](.github/workflows) |
| Release gate and model releases | [cargolens/api/gate.py](cargolens/api/gate.py), [cargolens/risk/release.py](cargolens/risk/release.py) |
| Argo CD application | [dkmwebapp gitops/apps](https://github.com/dkojo/dkmwebapp/blob/remodelled/gitops/apps/cargolens.yaml) |
| Signature policies and start-up gate | [dkmwebapp kyverno-policies](https://github.com/dkojo/dkmwebapp/tree/remodelled/gitops/platform-config/kyverno-policies), [bootstrap](https://github.com/dkojo/dkmwebapp/blob/remodelled/gitops/bootstrap/cargolens-admission-gate.yaml) |
| Database, secret, IAM role, WAF | [dkmwebapp infra/platform](https://github.com/dkojo/dkmwebapp/blob/remodelled/infra/platform/cargolens.tf) |
| Why each choice | [docs/DECISIONS.md](docs/DECISIONS.md), D-028 to D-030 |

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"        # Windows; use .venv/bin/python on Linux/macOS

# Generate the dataset (about 1 minute, about 370 MB, reproducible from the seed)
.venv/Scripts/python -m cargolens.synth.generate --n 4000 --out data/synthetic/v1

# Run the tests
.venv/Scripts/python -m pytest -q
```

### Phase 3: officer app

```bash
# Backend extras
.venv/Scripts/python -m pip install fastapi "uvicorn[standard]" sqlalchemy pyjwt bcrypt httpx

# Load the test-split arrivals into the app (runs the models, renders scan layers, creates demo accounts)
.venv/Scripts/python -m cargolens.api.seed --reset
#   -> random demo passwords are written to data/app/demo-credentials.txt (git-ignored)

# Development: API on :8000, web app on :5173 (proxies /api)
.venv/Scripts/python -m uvicorn cargolens.api.main:app --port 8000
cd web && npm install && npm run dev            # open http://localhost:5173

# Single-server mode: build the web app once; FastAPI then serves it at http://localhost:8000
cd web && npm run build
```

Roles: **officer** (screen and decide), **supervisor** (also dashboard and audit trail), **auditor**
(read-only, plus audit-chain verification). Inspection outcomes in the demo are *simulated* from the
synthetic ground truth and labelled as such.

### Phase 5: evaluation

```bash
.venv/Scripts/python -m cargolens.synth.generate --difficulty stress --n 1500 --out data/synthetic/stress
.venv/Scripts/python -m cargolens.risk.build --data data/synthetic/stress      # v2 models, no retraining
.venv/Scripts/python -m cargolens.evaluation.run                               # -> docs/evaluation.md, docs/figures/
```

### Phase 2: models

```bash
# PyTorch with CUDA (GTX 1650 / any NVIDIA GPU), then the ML extras
.venv/Scripts/python -m pip install torch --index-url https://download.pytorch.org/whl/cu126
.venv/Scripts/python -m pip install -e ".[ml]"

# 1. Scan model: final model + two cross-fitting halves (about 20 min each on a GTX 1650)
.venv/Scripts/python -m cargolens.vision.train --name full
.venv/Scripts/python -m cargolens.vision.train --name foldA --fold A
.venv/Scripts/python -m cargolens.vision.train --name foldB --fold B

# 2. Run the full analysis pipeline over every shipment
.venv/Scripts/python -m cargolens.risk.build

# 3. Train the risk ranker, run the ablation study, write models/risk_report.json
.venv/Scripts/python -m cargolens.risk.train

# 4. Case-file images for review (scan, goods map, concealment heatmap, reasons, risk factors)
.venv/Scripts/python -m cargolens.vision.visualize CL-003501 CL-003502
```

`data/synthetic/v1/preview.png` is a contact sheet of example scans with their declarations,
the scan-only weight estimate and the true weight.

## Repository layout

```
cargolens/
  catalog.py            goods categories, HS codes, value ranges (shared domain reference)
  synth/
    physics.py          X-ray physics model + scan-only weight estimator
    textures.py         how each goods category looks in a scan
    anomalies.py        planted concealments (dense block, organic packets, false wall)
    context.py          fictional countries, routes, traders and hidden risk structure
    generate.py         dataset generator (CLI)
    preview.py          contact sheet for human review
  vision/, analysis/    scan model, weight check, declaration parser, mismatch engine
  risk/                 risk ranker, explanations, versioned risk releases
  evaluation/           detection and cost-effectiveness evaluation
  api/                  web API, audit trail, release gate, data loader
web/                    officer web app (React + TypeScript)
deploy/                 Docker Compose (EC2) and Helm chart (EKS)
infra/                  Terraform for the EC2 demo, publishing scripts
tests/                  Python tests
docs/                   plan, decision log, models, security, evaluation, deployment record
data/                   generated data (git-ignored)
```
