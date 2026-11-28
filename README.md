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
| 6 | Secure delivery on the dkmwebapp platform | 🔄 step 2 of 4: ✅ CI pipeline with Gitleaks, Trivy, SBOM (Syft) and keyless Cosign signing ([.github/workflows/ci.yml](.github/workflows/ci.yml)); 🔄 GitOps deployment on the dkmwebapp EKS platform with Argo CD and a Kyverno signature check ([deploy/helm](deploy/helm), [docs/deployment.md](docs/deployment.md)) |

Dissertation support: [chapter plan](docs/dissertation/chapter-plan.md), [annotated references](docs/dissertation/references.md), [demo script](docs/presentation/demo-script.md).

See [docs/PLAN.md](docs/PLAN.md) for the full plan and timeline, [docs/DECISIONS.md](docs/DECISIONS.md)
for the reasoning behind each choice, and [docs/data-generation.md](docs/data-generation.md)
for how the synthetic data is made.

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
tests/                  generator tests
docs/                   plan, decision log, data documentation
data/                   generated data (git-ignored)
```
