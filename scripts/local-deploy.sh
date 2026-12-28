#!/usr/bin/env bash
# Optional deployment from a trusted terminal with AWS CLI credentials, using Terraform outputs.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_REGION=$(terraform -chdir=terraform output -raw aws_region)
export RELEASE_BUCKET=$(terraform -chdir=terraform output -raw release_bucket)
export ASG_NAME=$(terraform -chdir=terraform output -raw asg_name)
export TARGET_GROUP_ARN=$(terraform -chdir=terraform output -raw target_group_arn)
bash scripts/deploy.sh "${1:-$(git rev-parse HEAD)}" "${2:-}"
