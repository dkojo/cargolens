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
  wave  1  Rollout (2 pods)    init container fetches and verifies the same archive, copies the scan images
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

## Canaries for new risk models (Phase 6, step 3)

Scores come from offline inference (D-021) and live in one shared database, so a new risk model is **data**. Loading
it over the old scores would change every officer's queue at once, with nothing to roll back to. Releases are
therefore versioned and only ever added:

```text
GPU workstation   python -m cargolens.risk.release --version r2    trained and chosen on validation data
                  infra/publish-release.sh <file>                  private S3, named by its SHA-256
Git               values-prod.yaml: riskModel {version, sha256}    a reviewed commit starts the canary
Argo CD           wave 0  load Job    checks the SHA-256, adds r2's scores beside the existing ones
                  wave 1  Rollout     1. gate Job (before any r2 pod exists): r2 against the BASELINE
                                      2. 25% of requests for 5 min, 50% for 5 min, then 100%
                                         with the canary pods' error rate and p95 latency from Prometheus
```

| Control | Behaviour |
|---|---|
| Release file | pinned by SHA-256 in Git; must score every shipment exactly once, each with an explanation, or it is refused whole |
| Gate (`cargolens/api/gate.py`) | rejects if AUC drops by more than 0.01, detection at a 20% budget by more than 0.02, fewer than 70% of the baseline's top quarter stay there, or no/over 30% of shipments are "high" |
| Pods | refuse to start with a model that is not loaded, incomplete or not approved |
| Missing scores | an error (503), never a shorter queue |
| Live health | two bad readings (success below 95%, or p95 above 2.5 s) end the canary; no traffic is inconclusive and pauses it for a person |
| Rollback | the previous pods and their scores were never changed; traffic returns to them |
| Accountability | every page shows its model; a decision records the model and score the officer saw; gate verdicts are in the audit chain |

**After a rejected canary, revert the commit.** Argo CD then shows the app healthy again. If a rejected version is
left in Git, the next platform session starts from an empty database, where a Rollout has no stable version and skips
its steps. The load Job runs the gate itself in that case, so the sync fails and the model is still not served.

**What this does not do.** The load balancer splits *requests*, so during a canary an officer's pages can come from
either model; the page says which. Load balancer stickiness would hide that, but it takes precedence over the weights
([AWS re:Post](https://repost.aws/knowledge-center/elb-alb-stickiness)), so a rollback would not reach an officer
already "stuck" to the rejected version. The gate uses synthetic ground truth; a real one would have only past
inspection results, which are delayed and biased towards what was inspected. The served shipments are the test split,
so gate figures are operational checks and not dissertation results, which stay on the baseline (`evaluation.md`).

**Local test, 29 Nov 2026** (kind, Kubernetes 1.37, the platform's Argo Rollouts 2.43.12 and kube-prometheus-stack
93.2.2 charts, PostgreSQL 17, simulated officer traffic at about 4 requests per second, 3-minute steps). Candidates:
r2, all features with new settings chosen on validation; r3, trader and route features only (deliberately weak); r4,
the same model as r2 under another name.

| Case | Result |
|---|---|
| r3 (weak) | Gate rejected it in seconds: AUC 0.740 against 0.985, detection at 20% 45% against 87%. No r3 pod was created; every response stayed on the baseline. Reverting made the app healthy again |
| r2 (good) | Gate passed (AUC 0.986 against 0.985, 99% overlap). About a third, then half of the responses came from r2, then all. 11 of 11 health readings passed, no failed requests |
| r4 (passes the gate, then breaks) | One of its score rows was deleted mid-canary. The app answered 503 instead of hiding the shipment; the canary was aborted 69 s later and, once its pod was removed, every response came from r2 again. 47 requests failed, all with 503 |
| No traffic | Inconclusive after five empty readings: the rollout paused for a person instead of passing |
| Fresh database, r3 left in Git | Load Job ran the gate and failed the sync; pods created anyway refused to start |
| Fresh database, r2 in Git | Gate passed in the load Job; both pods served r2 |
| Wrong checksum | Load Job refused the file; sync stopped |
| Audit | Chain valid over 870 entries, with the gate's verdicts in it |

Not tested locally: the real load balancer's weights (kind split traffic by pod count), Kyverno on the gate Job, S3 and
Karpenter.

**EKS session, 29 Nov 2026** (image `8ca19e5`, digest `sha256:1069fc9e...`; officer traffic of about one request per
second from the approved IP, through the WAF and load balancer; 5-minute steps). Each change was a commit on `main`.

| Model, commit | Result |
|---|---|
| r3 (weak), `8c27b8a` | Pushed 09:18:13; gate rejected it at 09:18:42 (AUC 0.740 against 0.985) and the canary was aborted by 09:18:54. No r3 pod was created; every response stayed on the baseline. The gate Job ran from the signed image, admitted by Kyverno; its scores came from S3 |
| r2 (good), `62b031f` | Gate passed at 09:22:00. The load balancer's rule read 75/25 with stickiness off; 25% from 09:22, 50% from 09:27, Healthy on r2 at 09:32:56, and every response from r2 for the following minute. 19 of 19 readings passed for success rate and for latency (about 48 ms at p95). No failed requests |
| r4 (r2 under another name), `2248df5` | Passed the gate, then one of its score rows was deleted at 09:37:32. Success-rate readings of 0.89 and 0.73; aborted about 80 s after the deletion. 10 requests failed, all 503, then every response came from r2 |
| Back to r2, `642066d` | Healthy at once. Audit chain valid over 439 entries, with one rejection (r3) and two approvals (r2, r4) |

Not tested on EKS: a canary with no traffic, and a decision taken during a canary (both tested locally).

## Deployment record

| Date | Event |
|---|---|
| 27 Nov 2026 | First deployment to the project AWS account (us-east-1), image `1a8ba3c0addb`, 600 test-split shipments loaded. Let's Encrypt certificate issued. Verified: HTTPS only (HTTP redirects), HSTS/CSP present, ports 22/5432 closed, credentials in SSM (SecureString), `.env` mode 600, browser test clean. Two first-run issues fixed: invalid security-group rule descriptions (apostrophes) and a missing cron package on Amazon Linux 2023. |
| 28 Nov 2026 (20:26 to 21:36 UTC) | **First live EKS session** (Phase 6, step 2), dkmwebapp at `45dbe31`, CargoLens at `66800bd` (image `24298c9`, digest `sha256:7a128606...`). Terraform: 131 resources added. Argo CD: `cargolens` Synced and Healthy at 21:34, two pods, each Ready only after the ALB reported its target healthy. Load Job completed; on the next sync it kept the existing data (`--if-empty`). HTTPS with a valid certificate, HTTP redirects (301), HSTS/CSP present; officer and auditor sign-in, 600 shipments, audit chain valid, officer refused the audit log (403). WAF: approved IP 200; a request from a cluster pod (NAT IP, not approved) 403, and the WAF's sampled requests show it blocked by `approved-ips-only`; SQL-injection probe from the approved IP 403. Container: UID 10001, read-only root filesystem. Live admission tests (server-side dry run, 21:08): signed digest admitted; unsigned digest from the same repository, existing tag instead of digest, foreign image and pod without limits all denied. |
| 28 Nov 2026 (22:15 UTC onwards) | Same session, teardown. A first `session-down.sh` run was interrupted on request to take screenshots, after it had deleted the app and monitoring Applications; the cluster and databases were not touched. The apps were redeployed from Git: CargoLens Synced and Healthy again by 22:20, load Job kept the existing data, earlier audit entries still present, pods created with Kyverno's policies already active. The second teardown destroyed all 131 resources; the leftover check found nothing billable and the Terraform state is empty. |
| 29 Nov 2026 (08:53 to 10:44 UTC) | **Second EKS session** (Phase 6, step 3), dkmwebapp at `9cae067`, CargoLens image `8ca19e5`. Terraform: 131 resources added. `session-up.sh` ran end to end with no manual step (exit 0 at 09:08). CargoLens served over HTTPS by 09:16. Canaries r3, r2 and r4: results above. WAF: approved IP 200, cluster NAT IP 403. Admission (server-side dry run): signed digest admitted, unsigned digest from the same repository and foreign image denied. Teardown: 131 resources destroyed (10:29 to 10:44), Terraform state empty, leftover check all clear; nothing billable left from the platform. The EC2 demo was not touched. |
| 29 Nov 2026 (13:21 UTC) | **EC2 demo updated in place** from `main` at `d3d138b` (image `d3d138b81a6d-20261129132029`, replacing `c7cc5bb42ab8-20261128155921`), built locally and deployed from ECR with `infra/redeploy.sh`; not the signed CI image. Existing data kept: 600 shipments (598 pending, 1 cleared, 1 finding). Baseline risk model. Verified in a browser: the three roles sign in, new audit page works, audit chain valid, officer refused the audit log (403), HTTP redirects (308), HSTS/CSP present. The check itself added three sign-ins and one shipment view to the audit trail. |

**Issues found in the first session.**

| Issue | What happened | Action |
|---|---|---|
| CPU architecture | Karpenter chose an arm64 node; CI builds amd64 only, so the load Job could not pull the image. The Kyverno CLI checks before the session could not catch this. | Fixed during the session: the chart requires amd64 nodes (PR #3). Second session: the pool held two arm64 nodes; CargoLens ran only on amd64 |
| Stuck sync | Argo CD kept waiting on the failed load Job at the old revision, so the fix was not picked up until that sync was terminated by hand | Job deadline 300 s, and retries use the newest commit (dkmwebapp). Local kind test (deadline shortened to 45 s): fixed on the first retry; the old settings were still retrying the broken commit after six minutes. Second session: not exercised (the load Job never failed) |
| Argo CD bootstrap | `session-up.sh` stopped because the local Helm repository cache was missing; its last steps were run by hand | Helm `--repo` with its own empty configuration (dkmwebapp). A first fix with `--repo` alone failed the test. Rendering tested with an empty cache. Second session: ran end to end, exit 0 |
| Load balancer webhook | A re-sync regenerated the AWS Load Balancer Controller's self-signed certificate and left the webhook with the old CA. Service creation failed, which delayed Kyverno and several other apps. Re-synced and restarted by hand. | Argo CD keeps the first certificate; the unused Service webhook is off (dkmwebapp). Local kind test: unchanged through refreshes and a forced sync, where the old manifest regenerated it. The mismatch itself was not reproduced. Second session: the Secret and all eight webhooks held the same CA, with no manual step |
| Admission gap at start-up | The first load Job pod was created at 20:52, before Kyverno's policies existed (21:07). It never ran (image pull failure), and every pod now serving was created after the policies, but nothing makes CargoLens wait for them. | A native admission policy denies `cargolens` pods until Kyverno's image policies are ready (dkmwebapp). Local kind test: 0 of 203 unsigned attempts admitted as the policies became ready (control without the gate: admitted). Second session: five load Job pods denied before the signature policy existed; the first was admitted at 09:13:45, with both policies ready |
| Zone spread | Both API pods ran on the same node: the zone spread is a preference (`ScheduleAnyway`), not a guarantee, so one node failure would stop the service | Hard spread across nodes. Local kind test: different nodes, rollouts with only two nodes work, the second pod waits if there is one node. Second session: different nodes and zones, both from Karpenter |

**Issues found in the second session.**

| Issue | What happened | Action |
|---|---|---|
| Settings-only commits rebuild the image | Every push to `main` builds a new image, whose digest commit would restart a canary halfway. The five canary commits used `[skip ci]` | CI ignores pushes that change only `values-prod.yaml`; pull requests still run every check |
| Audit page | Showed that a model was approved or rejected, but not which one (the entry's payload holds it) | Fixed 29 Nov 2026, after the session: names the model, the file and the figures behind the verdict, with a filter for verdicts; decisions show the model and score. The payload is part of the hash, so this works for old entries too. Tested locally with the real r2 and r3 releases, not on EKS |
| Argo CD | `platform` showed OutOfSync on the `kyverno` Application, which was itself Synced and Healthy. Cause not found | Open |
