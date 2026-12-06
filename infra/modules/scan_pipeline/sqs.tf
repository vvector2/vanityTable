# One queue per consumer, each with a dead-letter queue. Standard queues: every consumer is
# idempotent (pages are sets in the scan job, listings are keyed by sourceId).
locals {
  queues = {
    orchestrator = { consumer = "job-orchestrator" }
    scraper      = { consumer = "olx-scraper" }
    publisher    = { consumer = "listing-publisher" }
  }
}

resource "aws_sqs_queue" "dlq" {
  for_each                  = local.queues
  name                      = "${var.name}-scan-${each.key}-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum, to look at what failed
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "scan" {
  for_each = local.queues
  name     = "${var.name}-scan-${each.key}"
  # AWS guidance for Lambda consumers: 6 x the function timeout, so a message is not handed to
  # another invocation while the first one may still be working on it.
  visibility_timeout_seconds = 6 * local.timeouts[each.value.consumer]
  # Scans are short-lived; an old message belongs to a job that has already timed out.
  message_retention_seconds = 86400
  sqs_managed_sse_enabled   = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = 3
  })
}
