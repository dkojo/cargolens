#!/usr/bin/env bash
# Pack data/bundle into one archive and upload it to the private artifacts bucket for the Kubernetes
# deployment (docs/deployment.md, Phase 6). The object name contains the archive's own SHA-256, so an
# uploaded bundle is never replaced in place. Prints the two values the deployment needs:
#   sha256 -> deploy/helm/values-prod.yaml (bundle.sha256, in Git: not secret, and it pins the data)
#   uri    -> the cargolens_bundle_uri Terraform variable in dkmwebapp's git-ignored local tfvars
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
[[ -f data/bundle/manifest.json ]] || { echo "No bundle. Run: python -m cargolens.api.bundle"; exit 1; }
REGION=$(awk -F'"' '/^region/{print $2}' infra/terraform/terraform.tfvars 2>/dev/null || true); REGION=${REGION:-us-east-1}
BUCKET=$(terraform -chdir=infra/terraform output -raw artifacts_bucket | tr -d '\r')

TMP=data/.bundle-upload; rm -rf "$TMP"; mkdir -p "$TMP"; trap 'rm -rf "$TMP"' EXIT   # inside git-ignored data/
tar -czf "$TMP/bundle.tar.gz" -C data bundle
SHA=$(sha256sum "$TMP/bundle.tar.gz" | cut -d' ' -f1)
KEY="bundles/bundle-${SHA:0:16}.tar.gz"
aws s3 cp --region "$REGION" --only-show-errors "$TMP/bundle.tar.gz" "s3://$BUCKET/$KEY"
echo "sha256: $SHA"
echo "uri:    s3://$BUCKET/$KEY"
