# Scan pipeline (jobOrchestrator/, olxScraper/, listingPublisher/): three container Lambdas connected
# by SQS queues. See docs/feature/SyncScaling.Feature.md and docs/awsArchitecture.md.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}
