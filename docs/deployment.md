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

The live EC2 demo still deploys from ECR with `infra/redeploy.sh`. Every push to `main` also deploys to the
dkmwebapp EKS platform (next section), where Kyverno admits only images signed by this pipeline.

## Kubernetes on the dkmwebapp platform (Phase 6, step 2)

CargoLens runs as a second tenant on [dkmwebapp](https://github.com/dkojo/dkmwebapp), an EKS platform that is
created from Terraform and Git for a work session (about 20 minutes) and destroyed afterwards. The EC2 demo
stays the always-on deployment; the EKS deployment shows the same app under GitOps and admission control.

```text
git push main -> CI: test, scan, build, sign (Cosign keyless) -> ghcr.io/dkojo/cargolens@sha256:...
              -> CI bot commit: new digest in deploy/helm/values-prod.yaml ("Deploy cargolens <commit>")
Argo CD (dkmwebapp gitops/apps/cargolens.yaml) syncs deploy/helm/cargolens with values-prod.yaml:
  wave -1  ExternalSecret      dkm/cargolens from Secrets Manager: database URL, signing key, bundle URI, passwords
  wave  0  Job cargolens-load  fetch the bundle archive from private S3, verify its SHA-256, load PostgreSQL if empty
  wave  1  Deployment (2 pods) init container fetches and verifies the same archive, copies the scan images
Kyverno admits a pod only if every image is ghcr.io/dkojo/cargolens@sha256:... AND signed by ci.yml on main
ALB (own group) + AWS WAF: approved IPs only, AWS managed rules, rate limit -> https://cargolens.<domain>
```

| Piece | Where |
|---|---|
| Helm chart, production values (digest, bundle checksum, host) | `deploy/helm/` (this repo) |
| Argo CD Application, Kyverno policies for the `cargolens` namespace | dkmwebapp `gitops/` |
| RDS PostgreSQL, Secrets Manager secret, Pod Identity (S3 read of `bundles/*` only), WAF | dkmwebapp `infra/platform/cargolens.tf` |
| TLS certificate | dkmwebapp `infra/foundation/certificate.tf` (permanent, so sessions never wait for DNS validation) |

**What stays out of Git.** The bucket name (it contains the account ID) and the approved IPs live in dkmwebapp's
git-ignored `envs/prod.local.tfvars` (`cargolens_bundle_uri`, `admin_cidrs`). The bundle's SHA-256 *is* in Git
(`bundle.sha256`): it is not secret, and it pins the data, so a different archive under the same name is refused.
The demo passwords are generated by Terraform, stored in Secrets Manager and never written to disk; print them
with `terraform output cargolens_credentials_command` in dkmwebapp's `infra/platform`.

**Publishing a new bundle:** `infra/publish-bundle.sh` packs `data/bundle`, uploads it as
`bundles/bundle-<sha256 prefix>.tar.gz` and prints the SHA-256 (for `values-prod.yaml`) and the URI (for the
local tfvars).

**Pod security.** Pod Security `restricted` on the namespace: non-root (UID 10001), no privilege escalation, all
capabilities dropped, seccomp `RuntimeDefault`, read-only root filesystem (scan images and `/tmp` on size-limited
`emptyDir` volumes), no Kubernetes API token mounted. Pods run only on Karpenter nodes, never two on one node, in different zones when possible,
with a PodDisruptionBudget.

**Checked before the first session** (Kyverno CLI against the rendered chart): the chart's pods pass all three
policies, including a live signature check of the published digest; a foreign image, a tag instead of a digest
and a pod without limits are rejected; and the CI-built but unsigned platform manifest inside the signed image
index (same repository, digest `sha256:bcbd2886...`) passes the registry allow-list but is **denied** by the
signature check.

## Deployment record

| Date | Event |
|---|---|
| 27 Nov 2026 | First deployment to the project AWS account (us-east-1), image `1a8ba3c0addb`, 600 test-split shipments loaded. Let's Encrypt certificate issued. Verified: HTTPS only (HTTP redirects), HSTS/CSP present, ports 22/5432 closed, credentials in SSM (SecureString), `.env` mode 600, browser test clean. Two first-run issues fixed: invalid security-group rule descriptions (apostrophes) and a missing cron package on Amazon Linux 2023. |
| 28 Nov 2026 (20:26 to 21:36 UTC) | **First live EKS session** (Phase 6, step 2), dkmwebapp at `45dbe31`, CargoLens at `66800bd` (image `24298c9`, digest `sha256:7a128606...`). Terraform: 131 resources added. Argo CD: `cargolens` Synced and Healthy at 21:34, two pods, each Ready only after the ALB reported its target healthy. Load Job completed; on the next sync it kept the existing data (`--if-empty`). HTTPS with a valid certificate, HTTP redirects (301), HSTS/CSP present; officer and auditor sign-in, 600 shipments, audit chain valid, officer refused the audit log (403). WAF: approved IP 200; a request from a cluster pod (NAT IP, not approved) 403, and the WAF's sampled requests show it blocked by `approved-ips-only`; SQL-injection probe from the approved IP 403. Container: UID 10001, read-only root filesystem. Live admission tests (server-side dry run, 21:08): signed digest admitted; unsigned digest from the same repository, existing tag instead of digest, foreign image and pod without limits all denied. |
| 28 Nov 2026 (22:15 UTC onwards) | Same session, teardown. A first `session-down.sh` run was interrupted on request to take screenshots, after it had deleted the app and monitoring Applications; the cluster and databases were not touched. The apps were redeployed from Git: CargoLens Synced and Healthy again by 22:20, load Job kept the existing data, earlier audit entries still present, pods created with Kyverno's policies already active. The second teardown destroyed all 131 resources; the leftover check found nothing billable and the Terraform state is empty. |

**Issues found in that session.**

| Issue | What happened | Action |
|---|---|---|
| CPU architecture | Karpenter chose an arm64 node; CI builds amd64 only, so the load Job could not pull the image. The Kyverno CLI checks before the session could not catch this. | Fixed during the session: the chart requires amd64 nodes (PR #3) |
| Stuck sync | Argo CD kept waiting on the failed load Job at the old revision, so the fix was not picked up until that sync was terminated by hand | Job deadline 300 s, and retries use the newest commit (dkmwebapp). Local kind test (deadline shortened to 45 s): fixed on the first retry; the old settings were still retrying the broken commit after six minutes. Not yet run on EKS |
| Argo CD bootstrap | `session-up.sh` stopped because the local Helm repository cache was missing; its last steps were run by hand | Helm `--repo` with its own empty configuration (dkmwebapp). A first fix with `--repo` alone failed the test. Rendering tested with an empty cache; not yet run in a session |
| Load balancer webhook | A re-sync regenerated the AWS Load Balancer Controller's self-signed certificate and left the webhook with the old CA. Service creation failed, which delayed Kyverno and several other apps. Re-synced and restarted by hand. | Argo CD keeps the first certificate; the unused Service webhook is off (dkmwebapp). Local kind test: unchanged through refreshes and a forced sync, where the old manifest regenerated it. The mismatch itself was not reproduced. Not yet run on EKS |
| Admission gap at start-up | The first load Job pod was created at 20:52, before Kyverno's policies existed (21:07). It never ran (image pull failure), and every pod now serving was created after the policies, but nothing makes CargoLens wait for them. | A native admission policy denies `cargolens` pods until Kyverno's image policies are ready (dkmwebapp). Local kind test: 0 of 203 unsigned attempts admitted as the policies became ready (control without the gate: admitted). Not yet run on EKS |
| Zone spread | Both API pods ran on the same node: the zone spread is a preference (`ScheduleAnyway`), not a guarantee, so one node failure would stop the service | Hard spread across nodes. Local kind test: different nodes, rollouts with only two nodes work, the second pod waits if there is one node. Not yet run with Karpenter |
