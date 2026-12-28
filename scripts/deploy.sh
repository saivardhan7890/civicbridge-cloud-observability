#!/usr/bin/env bash
# Usage: AWS_REGION=... RELEASE_BUCKET=... ASG_NAME=... TARGET_GROUP_ARN=... ./scripts/deploy.sh COMMIT_SHA [--existing]
set -Eeuo pipefail
cd "$(dirname "$0")/.."
: "${AWS_REGION:?}" "${RELEASE_BUCKET:?}" "${ASG_NAME:?}" "${TARGET_GROUP_ARN:?}"
export AWS_DEFAULT_REGION="$AWS_REGION"
SHA="${1:-}"
[[ "$SHA" =~ ^[a-f0-9]{40}$ ]] || { echo "Provide a full lowercase 40-character Git commit SHA." >&2; exit 1; }
if [[ "${2:-}" == "--existing" ]]; then
  aws s3api head-object --bucket "$RELEASE_BUCKET" --key "releases/$SHA.tar.gz" >/dev/null
  aws s3api head-object --bucket "$RELEASE_BUCKET" --key "releases/$SHA.sha256" >/dev/null
else
  git rev-parse --verify HEAD | grep -qx "$SHA" || { echo "SHA must match checked-out HEAD."; exit 1; }
  git diff --quiet HEAD -- backend frontend deploy || { echo "Commit all application changes first."; exit 1; }
  [[ -z "$(git ls-files --others --exclude-standard backend frontend deploy)" ]] || { echo "Commit untracked application files first."; exit 1; }
  bash scripts/package.sh
  # Do not overwrite commit-addressed artifacts with different source.
  if aws s3api head-object --bucket "$RELEASE_BUCKET" --key "releases/$SHA.tar.gz" >/dev/null 2>&1; then
    EXISTING=$(aws s3 cp "s3://$RELEASE_BUCKET/releases/$SHA.sha256" - --only-show-errors)
    [[ "$EXISTING" == "$(cat dist/civicbridge-release.sha256)" ]] || { echo "Release already exists with different bytes."; exit 1; }
  else
    aws s3 cp dist/civicbridge-release.tar.gz "s3://$RELEASE_BUCKET/releases/$SHA.tar.gz" --only-show-errors
    aws s3 cp dist/civicbridge-release.sha256 "s3://$RELEASE_BUCKET/releases/$SHA.sha256" --only-show-errors
  fi
fi
# Ensure no other refresh is running before changing the release pointer.
STATUS=$(aws autoscaling describe-instance-refreshes --auto-scaling-group-name "$ASG_NAME" --max-records 1 --query 'InstanceRefreshes[0].Status' --output text)
case "$STATUS" in Pending|InProgress|Baking|Cancelling|RollbackInProgress) echo "A refresh is already active: $STATUS"; exit 1;; esac
printf '%s\n' "$SHA" | aws s3 cp - "s3://$RELEASE_BUCKET/current.txt" --only-show-errors
DESIRED=$(aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$ASG_NAME" --query 'AutoScalingGroups[0].DesiredCapacity' --output text)
[[ "$DESIRED" =~ ^[0-9]+$ ]] || { echo "Auto Scaling group not found"; exit 1; }
if (( DESIRED == 0 )); then
  aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$ASG_NAME" --min-size 1 --desired-capacity 1
  echo "Initial instance requested."
else
  REFRESH=$(aws autoscaling start-instance-refresh --auto-scaling-group-name "$ASG_NAME" --preferences '{"MinHealthyPercentage":100,"MaxHealthyPercentage":200,"InstanceWarmup":180,"SkipMatching":false}' --query InstanceRefreshId --output text)
  echo "Instance refresh: $REFRESH"
fi
# Wait up to 30 minutes; do not report success without a healthy fleet.
for i in $(seq 1 90); do
  if [[ -n "${REFRESH:-}" ]]; then
    PHASE=$(aws autoscaling describe-instance-refreshes --auto-scaling-group-name "$ASG_NAME" --instance-refresh-ids "$REFRESH" --query 'InstanceRefreshes[0].Status' --output text)
    echo "Refresh status: $PHASE"
    case "$PHASE" in Failed|Cancelled|RollbackFailed|RollbackSuccessful) echo "Refresh did not succeed. See runbook for rollback."; exit 1;; esac
    if [[ "$PHASE" != "Successful" ]]; then sleep 20; continue; fi
  fi
  EXPECTED=$(aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$ASG_NAME" --query 'AutoScalingGroups[0].DesiredCapacity' --output text)
  HEALTHY=$(aws elbv2 describe-target-health --target-group-arn "$TARGET_GROUP_ARN" --query 'length(TargetHealthDescriptions[?TargetHealth.State==`healthy`])' --output text)
  echo "Healthy targets: $HEALTHY/$EXPECTED"
  if [[ "$HEALTHY" =~ ^[0-9]+$ && "$EXPECTED" =~ ^[0-9]+$ ]] && (( EXPECTED >= 1 && HEALTHY >= EXPECTED )); then
    echo "Release $SHA deployed and healthy."
    exit 0
  fi
  sleep 20
done
echo "Deployment timed out. Inspect EC2 console, CloudWatch and ASG activity before retrying." >&2
exit 1
