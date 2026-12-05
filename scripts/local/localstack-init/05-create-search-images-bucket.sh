#!/bin/bash
# Creates the private bucket for the searches' reference images (AiSearch.Feature.md, section 5).
# Runs inside the LocalStack container once it is ready. The name matches IMAGES_BUCKET in
# scripts/local/launch.ps1 and tests/e2e/docker-compose.yml.
set -euo pipefail

BUCKET=toaletka-search-images

if awslocal s3api head-bucket --bucket "$BUCKET" > /dev/null 2>&1; then
  echo "Bucket $BUCKET already exists"
  exit 0
fi

awslocal s3api create-bucket --bucket "$BUCKET" \
  --create-bucket-configuration LocationConstraint=eu-central-1 > /dev/null

echo "Created bucket $BUCKET"
