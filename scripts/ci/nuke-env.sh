#!/usr/bin/env bash
# Stops and removes one AWS environment: the Listings table (all decisions), the Searches and ScanJobs
# tables, the Lightsail service, the sync Lambda, CloudFront, the buckets and the ECR images. The
# counterpart of deploy.sh. By default the Cognito user pool (with its users), its domain, the sync,
# admin and local app clients and their secrets are kept, so a redeploy needs no new users or
# secrets; only the deployed UI client is created again. --hard removes everything in the state.
# Usage: ./scripts/ci/nuke-env.sh --env dev|prod [--hard] [--yes]
#   --env   Environment: settings and AWS account from infra/environments/<env>.tfvars, state bucket
#           and key from infra/environments/<env>.s3.tfbackend. Sign in to that account first.
#   --hard  Also remove the Cognito user pool, its users and app clients.
#   --yes   Destroy without asking. Required in GitHub Actions, which has no terminal to answer.
# The state bucket itself is kept, so ./scripts/local/deploy.sh can build the environment again.
# GitHub Actions runs it with --yes from the "Destroy environment" workflow (destroy.yml).
# Needs Terraform >= 1.10 and the AWS CLI (signed in). See infra/README.md.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib/deploy-common.sh"

env=""
auto_approve=false
hard=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env) env="$2"; shift 2 ;;
    --hard) hard=true; shift ;;
    --yes|-y) auto_approve=true; shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

use_env "$env"

require terraform
require aws

# Never destroy one environment from the other's account.
if ! check_account; then
  echo "Sign in to the $env account, e.g. AWS_PROFILE=<$env profile> $0 --env $env" >&2
  exit 1
fi

tf_init

if state_empty; then
  echo "The $env Terraform state is empty; nothing to remove."
  exit 0
fi

if $hard; then mode=hard; else mode=soft; fi

trap 'rm -f "$plan"' EXIT
tf_plan_destroy "$hard"
if [[ "$destroy_count" -eq 0 ]]; then
  echo "Only the kept Cognito resources are left in the $env state; nothing to remove. Use --hard to remove them too."
  exit 0
fi
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  {
    echo "### Terraform destroy ($mode): $env"
    echo '```'
    tf show -no-color tfplan | grep -E '^Plan:|^No changes' || true
    echo '```'
  } >> "$GITHUB_STEP_SUMMARY"
fi

if ! $auto_approve; then
  echo
  echo "This permanently deletes the $env environment ('$name' in account $account), including every"
  echo "accepted and rejected listing in the Listings table and every saved search."
  if $hard; then
    echo "Hard delete: the Cognito user pool, its users and app clients are deleted too."
  else
    echo "The Cognito user pool, its users and the sync, admin and local app clients are kept."
  fi
  echo "It cannot be undone."
  read -r -p "Type the environment name ($env) to continue: " answer
  [[ "$answer" == "$env" ]] || { echo "Aborted; nothing removed."; exit 1; }
fi

tf_destroy "$hard"

step "Done"
if $hard; then
  echo "The $env environment is removed. The state bucket is kept; ./scripts/local/deploy.sh --env $env rebuilds everything."
else
  echo "The $env environment is removed except Cognito. ./scripts/local/deploy.sh --env $env rebuilds the rest."
fi
