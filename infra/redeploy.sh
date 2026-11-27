#!/usr/bin/env bash
# Roll out a new app version to the running server IN PLACE (database and audit trail are kept).
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
TF="terraform -chdir=infra/terraform"
REGION=$(awk -F'"' '/^region/{print $2}' infra/terraform/terraform.tfvars 2>/dev/null || true); REGION=${REGION:-us-east-1}
ECR=$($TF output -raw ecr_repository_url | tr -d '\r'); BUCKET=$($TF output -raw artifacts_bucket | tr -d '\r'); IID=$($TF output -raw instance_id | tr -d '\r')
TAG="$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%d%H%M%S)"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR%%/*}"
docker build -t "$ECR:$TAG" . && docker push "$ECR:$TAG"
aws s3 cp --region "$REGION" --only-show-errors deploy/docker-compose.yml "s3://$BUCKET/deploy/docker-compose.yml"
aws s3 cp --region "$REGION" --only-show-errors deploy/Caddyfile "s3://$BUCKET/deploy/Caddyfile"

CMD="set -e; cd /opt/cargolens; \
aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin ${ECR%%/*}; \
aws s3 cp --region $REGION s3://$BUCKET/deploy/docker-compose.yml docker-compose.yml; \
aws s3 cp --region $REGION s3://$BUCKET/deploy/Caddyfile Caddyfile; \
sed -i 's|^API_IMAGE=.*|API_IMAGE=$ECR:$TAG|' .env; \
docker compose pull --quiet && docker compose up -d && docker image prune -f >/dev/null"
CID=$(aws ssm send-command --region "$REGION" --instance-ids "$IID" --document-name AWS-RunShellScript \
  --comment "cargolens redeploy $TAG" --parameters "commands=[\"$CMD\"]" --query Command.CommandId --output text)
aws ssm wait command-executed --region "$REGION" --command-id "$CID" --instance-id "$IID" || true
aws ssm get-command-invocation --region "$REGION" --command-id "$CID" --instance-id "$IID" \
  --query '{status:Status,out:StandardOutputContent,err:StandardErrorContent}' --output yaml
