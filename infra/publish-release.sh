#!/usr/bin/env bash
# Upload one risk release (made by: python -m cargolens.risk.release --version <v>) beside the data bundle in the
# private artifacts bucket. The object name contains the file's own SHA-256, so an uploaded release is never
# replaced in place. Then set riskModel.version and riskModel.sha256 in deploy/helm/values-prod.yaml.
#   infra/publish-release.sh data/releases/risk-<prefix>.json.gz
set -euo pipefail
FILE=$(realpath "${1:?usage: infra/publish-release.sh data/releases/risk-<prefix>.json.gz}")
cd "$(dirname "$0")/.."
REGION=$(awk -F'"' '/^region/{print $2}' infra/terraform/terraform.tfvars 2>/dev/null || true); REGION=${REGION:-us-east-1}
BUCKET=$(terraform -chdir=infra/terraform output -raw artifacts_bucket | tr -d '\r')
SHA=$(sha256sum "$FILE" | cut -d' ' -f1)
aws s3 cp --region "$REGION" --only-show-errors "$FILE" "s3://$BUCKET/bundles/risk-${SHA:0:16}.json.gz"
echo "sha256: $SHA"
