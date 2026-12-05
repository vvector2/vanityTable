#!/bin/bash
# Creates the Usage table from docs/schema.md (empty): AI search tokens per user per day.
# Runs inside the LocalStack container once it is ready.
set -euo pipefail

TABLE=Usage

if awslocal dynamodb describe-table --table-name "$TABLE" > /dev/null 2>&1; then
  echo "Table $TABLE already exists"
  exit 0
fi

awslocal dynamodb create-table \
  --table-name "$TABLE" \
  --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=id,AttributeType=S \
  --key-schema AttributeName=id,KeyType=HASH > /dev/null

awslocal dynamodb wait table-exists --table-name "$TABLE"

echo "Created table $TABLE"
