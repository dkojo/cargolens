# Deployment (AWS, private)

```
 GPU workstation (local)                         AWS account (us-east-1)
 ┌────────────────────────────┐                  ┌───────────────────────────────────────────────┐
 │ python -m cargolens.api.   │  image ──push──▶ │ ECR (private, scanned, immutable tags)        │
 │   bundle  (scan model +    │  bundle ─sync──▶ │ S3  (private, KMS, versioned, TLS-only)       │
 │   risk model, GPU)         │                  │ SSM Parameter Store (secrets, SecureString)   │
 │ docker build (no ML libs)  │                  │                                               │
 └────────────────────────────┘                  │ EC2 t3.small, encrypted EBS, no SSH           │
                                                 │  ┌───────── Docker ─────────────────────┐     │
 Officer's browser ──HTTPS :443 (allowed IPs)──▶ │  │ Caddy (TLS) ─▶ API ─▶ PostgreSQL     │     │
                                                 │  │               (internal network only)│     │
                                                 │  └──────────────────────────────────────┘     │
                                                 │ Daily EBS snapshots (7 kept)                  │
                                                 └───────────────────────────────────────────────┘
```

**Why this shape (DECISIONS D-021, D-022):** ML inference runs where the GPU is and exports a
checksummed bundle. The cloud tier only serves results, so it needs no PyTorch or GPU and costs
about $21/month. Everything is private by default: HTTPS only from listed IPs, no SSH, encrypted
storage, and secrets in SSM.

## Estimated cost (us-east-1, on-demand)

| Item | Monthly |
|---|---|
| EC2 t3.small (24/7) | ~$15.20 |
| EBS gp3 20 GB | ~$1.60 |
| Public IPv4 (Elastic IP) | ~$3.65 |
| EBS snapshots (7 incremental) | ~$0.30 |
| S3, ECR, KMS (AWS-managed keys), SSM, Session Manager | < $0.25 |
| **Total** | **~$21 / month (~$0.70 / day)** |

Stopping the instance when it is not needed removes the EC2 line (EBS and the IP keep charging).
`terraform destroy` removes everything.

## First deployment

Prerequisites: AWS CLI signed in, Docker running, Terraform ≥ 1.6, a bundle in `data/bundle`.

```bash
# 1. Export the bundle on the GPU machine (analyses + rendered scan layers + checksum)
.venv/Scripts/python -m cargolens.api.bundle

# 2. Private settings (git-ignored): infra/terraform/terraform.tfvars
#    region        = "us-east-1"
#    allowed_cidrs = ["<your public IP>/32"]     # curl https://checkip.amazonaws.com
#    budget_email  = "you@example.com"           # optional cost alert

# 3. Deploy (registry + bucket, push image + bundle, then network/secrets/server)
bash infra/deploy.sh

# 4. After 3-5 minutes, open the app_url output, and read the generated passwords:
terraform -chdir=infra/terraform output -raw get_demo_credentials | bash
```

> **Windows / Git Bash:** prefix AWS commands that contain `/cargolens/...` paths with
> `MSYS_NO_PATHCONV=1`, or Git Bash rewrites the parameter name into a Windows path.

## Operating it

| Task | Command |
|---|---|
| Roll out a new app version (keeps data) | `bash infra/redeploy.sh` |
| Your IP changed | edit `allowed_cidrs` in `terraform.tfvars`, then `terraform -chdir=infra/terraform apply` |
| Bootstrap log | `terraform -chdir=infra/terraform output -raw bootstrap_log` (then read the command's output in the SSM console) |
| Shell on the host (no SSH) | `aws ssm start-session --target <instance_id>` (needs the Session Manager plugin) |
| Pause costs | `aws ec2 stop-instances --instance-ids <id>` / `start-instances` |
| Remove everything | `terraform -chdir=infra/terraform destroy` (and delete the `/cargolens/demo_credentials` parameter) |

## Local production-like test (no AWS)

```bash
docker build -t cargolens-api:local .
cd deploy
# .env.local: DB_PASSWORD=..., APP_SECRET=..., SITE_ADDRESS=http://localhost, BUNDLE_DIR=../data/bundle
docker compose --env-file .env.local up -d
MSYS_NO_PATHCONV=1 docker compose --env-file .env.local exec api python -m cargolens.api.loader /bundle --reset
# open http://localhost
```

## CI pipeline (Phase 6, step 1)

`.github/workflows/ci.yml` runs on every pull request and every push to `main`, with the same checks as
the dkmwebapp platform:

| Stage | What it does | Fails the build when |
|---|---|---|
| Python tests | `pytest` (CPU PyTorch) | any test fails |
| Web checks | TypeScript type check, lint | type errors or lint errors |
| Gitleaks | secret scan over the full git history | a secret is found (accepted test fixture: `.gitleaksignore`) |
| Trivy image | scans the production image | a fixable HIGH or CRITICAL vulnerability |
| Trivy IaC | scans Terraform, Dockerfile, compose | a HIGH or CRITICAL misconfiguration (accepted, with reasons: `.trivyignore`) |
| Publish (main only) | pushes `ghcr.io/dkojo/cargolens:<commit>` with SLSA provenance | |
| SBOM (main only) | Syft SPDX bill of materials, attached as a signed attestation and a run artifact | |
| Sign (main only) | keyless Cosign signature tied to this workflow's GitHub identity (public Rekor log) | |

Verify a published image (replace the digest):

```bash
cosign verify ghcr.io/dkojo/cargolens@sha256:<digest> \
  --certificate-identity-regexp '^https://github.com/dkojo/cargolens/.github/workflows/ci.yml@' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

**Locked dependencies.** CI and the image install Python packages only from hash-locked files, as wheels
(`pip install --require-hashes --only-binary :all:`), and npm runs with `--ignore-scripts`: a tampered or
substituted package fails the install, and no package code runs at install time. SonarQube Cloud checks
this too (rules S8541, S8544, S6505). After changing `requirements-api.txt` or `requirements-ci.in`,
regenerate the locks for the Linux image (delete the old lock first, or uv keeps its old versions):

```bash
pip install uv
uv pip compile requirements-api.txt -o requirements-api.lock --generate-hashes \
  --python-version 3.13 --python-platform x86_64-manylinux_2_28 --no-header
uv pip compile requirements-ci.in -o requirements-ci.lock --generate-hashes \
  --python-version 3.13 --python-platform x86_64-manylinux_2_28 --no-header --emit-index-url \
  --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu \
  --index-strategy unsafe-best-match
```

The live EC2 demo still deploys from ECR with `infra/redeploy.sh`; later Phase 6 steps move CargoLens onto
the dkmwebapp EKS cluster, where Kyverno admits only images signed by this pipeline.

## Deployment record

| Date | Event |
|---|---|
| 27 Nov 2026 | First deployment to the project AWS account (us-east-1), image `1a8ba3c0addb`, 600 test-split shipments loaded. Let's Encrypt certificate issued. Verified: HTTPS only (HTTP redirects), HSTS/CSP present, ports 22/5432 closed, credentials in SSM (SecureString), `.env` mode 600, browser test clean. Two first-run issues fixed: invalid security-group rule descriptions (apostrophes) and a missing cron package on Amazon Linux 2023. |
