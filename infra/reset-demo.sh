#!/usr/bin/env bash
# Reset the live demo to a clean state before a rehearsal or presentation:
#   - reloads the 600 shipments (all back to "awaiting decision")
#   - clears decisions and the audit trail, starting a fresh hash chain
#   - generates NEW demo passwords and stores them encrypted in SSM (old ones stop working)
# Usage: bash infra/reset-demo.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
TF="terraform -chdir=infra/terraform"
REGION=$(awk -F'"' '/^region/{print $2}' infra/terraform/terraform.tfvars 2>/dev/null || true); REGION=${REGION:-us-east-1}
IID=$($TF output -raw instance_id | tr -d '\r')

CMD="set -e; cd /opt/cargolens; \
docker compose exec -T api python -m cargolens.api.loader /bundle --reset --credentials-out /srv/app/creds.txt; \
aws ssm put-parameter --region $REGION --name /cargolens/demo_credentials --type SecureString --overwrite \
  --value \\\"\$(docker compose exec -T api cat /srv/app/creds.txt)\\\" >/dev/null; \
docker compose exec -T api rm -f /srv/app/creds.txt; echo reset-ok"
CID=$(aws ssm send-command --region "$REGION" --instance-ids "$IID" --document-name AWS-RunShellScript \
  --comment "cargolens demo reset" --parameters "commands=[\"$CMD\"]" --query Command.CommandId --output text)
aws ssm wait command-executed --region "$REGION" --command-id "$CID" --instance-id "$IID" || true
aws ssm get-command-invocation --region "$REGION" --command-id "$CID" --instance-id "$IID" \
  --query '[Status,StandardOutputContent,StandardErrorContent]' --output text
echo
echo "New passwords:  MSYS_NO_PATHCONV=1 aws ssm get-parameter --with-decryption --name /cargolens/demo_credentials --query Parameter.Value --output text"
