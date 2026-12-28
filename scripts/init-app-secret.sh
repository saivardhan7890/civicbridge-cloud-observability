#!/usr/bin/env bash
# Run once after terraform apply. Existing credentials are never overwritten.
set -euo pipefail
cd "$(dirname "$0")/../terraform"
ARN=$(terraform output -raw app_secret_arn)
REGION=$(terraform output -raw aws_region)
export AWS_DEFAULT_REGION="$REGION"
VERSIONS=$(aws secretsmanager describe-secret --secret-id "$ARN" --query 'VersionIdsToStages' --output json)
if printf '%s' "$VERSIONS" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if any("AWSCURRENT" in v for v in (d or {}).values()) else 1)'; then
  echo "Application database secret already populated. Nothing changed."
  exit 0
fi
umask 077
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
python3 -c 'import json,secrets; print(json.dumps({"password":secrets.token_hex(32)}))' > "$TMP"
aws secretsmanager put-secret-value --secret-id "$ARN" --secret-string "file://$TMP" --query ARN --output text >/dev/null
echo "Application database secret created; value was not printed."
