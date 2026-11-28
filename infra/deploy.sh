#!/usr/bin/env bash
# First deployment of CargoLens to AWS (see docs/deployment.md).
#   1. create the private image registry and artefact bucket
#   2. build + push the API image, upload the bundle and stack files
#   3. create the network, secrets, IAM role and server (which bootstraps itself)
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
TF="terraform -chdir=infra/terraform"
REGION=$(awk -F'"' '/^region/{print $2}' infra/terraform/terraform.tfvars 2>/dev/null || true); REGION=${REGION:-us-east-1}

TAG="$(git rev-parse --short=12 HEAD)"
if [ -n "$(git status --porcelain -- cargolens web Dockerfile requirements-api.txt requirements-api.lock deploy)" ]; then
  TAG="$TAG-$(date -u +%Y%m%d%H%M%S)"     # uncommitted changes: never reuse a commit tag (ECR tags are immutable)
fi
[ -f data/bundle/manifest.json ] || { echo "No bundle. Run: python -m cargolens.api.bundle"; exit 1; }

echo "== 1/3 registry and bucket"
$TF init -input=false -upgrade=false >/dev/null
$TF apply -input=false -auto-approve \
  -target=aws_ecr_repository.api -target=aws_ecr_lifecycle_policy.api \
  -target=aws_s3_bucket.artifacts -target=aws_s3_bucket_public_access_block.artifacts \
  -target=aws_s3_bucket_ownership_controls.artifacts -target=aws_s3_bucket_server_side_encryption_configuration.artifacts \
  -target=aws_s3_bucket_versioning.artifacts -target=aws_s3_bucket_policy.artifacts_tls_only

read -r ECR BUCKET < <($TF show -json | python -c "
import json,sys
r={x['type']:x['values'] for x in json.load(sys.stdin)['values']['root_module']['resources']}
print(r['aws_ecr_repository']['repository_url'], r['aws_s3_bucket']['id'])" | tr -d '\r')

echo "== 2/3 image $TAG and bundle"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR%%/*}"
if aws ecr describe-images --region "$REGION" --repository-name "${ECR#*/}" --image-ids imageTag="$TAG" >/dev/null 2>&1; then
  echo "image $TAG already in ECR (tags are immutable), skipping push"
else
  docker build -t "$ECR:$TAG" .
  docker push "$ECR:$TAG"
fi
aws s3 sync --region "$REGION" --only-show-errors --delete data/bundle "s3://$BUCKET/bundle"
aws s3 cp --region "$REGION" --only-show-errors deploy/docker-compose.yml "s3://$BUCKET/deploy/docker-compose.yml"
aws s3 cp --region "$REGION" --only-show-errors deploy/Caddyfile "s3://$BUCKET/deploy/Caddyfile"

echo "== 3/3 network, secrets and server"
$TF apply -input=false -auto-approve -var "image_tag=$TAG"
echo
$TF output
echo
echo "The server is bootstrapping (about 3-5 minutes). Then open the app_url above."
