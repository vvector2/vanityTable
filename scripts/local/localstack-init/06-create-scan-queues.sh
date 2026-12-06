#!/bin/bash
# Creates the scan pipeline's SQS queues (docs/feature/SyncScaling.Feature.md), each with a
# dead-letter queue after 3 receives, like Terraform's module scan_pipeline.
# Runs inside the LocalStack container once it is ready. The names match scripts/local/launch.ps1
# and tests/e2e/docker-compose.yml.
set -euo pipefail

# name:visibility timeout in seconds (the scraper may wait minutes for retries of one page)
for entry in toaletka-scan-orchestrator:60 toaletka-scan-scraper:400 toaletka-scan-publisher:60; do
  name="${entry%%:*}"
  timeout="${entry##*:}"
  dlq_url=$(awslocal sqs create-queue --queue-name "$name-dlq" --query QueueUrl --output text)
  dlq_arn=$(awslocal sqs get-queue-attributes --queue-url "$dlq_url" --attribute-names QueueArn \
    --query Attributes.QueueArn --output text)
  awslocal sqs create-queue --queue-name "$name" --attributes "{
    \"VisibilityTimeout\": \"$timeout\",
    \"RedrivePolicy\": \"{\\\"deadLetterTargetArn\\\":\\\"$dlq_arn\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"
  }" > /dev/null
  echo "Created queue $name"
done
