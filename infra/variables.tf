variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "environment" {
  description = "dev or prod. Values per environment live in environments/<env>.tfvars."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod."
  }
}

variable "aws_account_id" {
  description = "Account of this environment in the AWS organization. Terraform stops in any other account."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "aws_account_id must be a 12-digit AWS account ID."
  }
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
}

# Frontend

variable "custom_domain" {
  description = "UI domain and the existing Route 53 hosted zone that holds it, e.g. { name = \"toaletka.example.com\", hosted_zone_name = \"example.com\" }. Null uses the *.cloudfront.net address."
  type = object({
    name             = string
    hosted_zone_name = string
  })
  default = null
}

variable "dev_callback_urls" {
  description = "Callback URLs of the local UI client (modules/common) for local development, e.g. [\"http://localhost:5173/\"]. Empty: no local client."
  type        = list(string)
  default     = []
}

# Listings API

# No default: an apply that forgets the tag would remove the running deployment.
variable "api_image_tag" {
  description = "Tag of the Listings API image in ECR, printed by scripts/local/build-api-image.ps1. Pass \"\" only before the first push; it skips the Lightsail deployment."
  type        = string
  nullable    = false
}

variable "ai_model_id" {
  description = "Anthropic model id for AI search (docs/feature/AiSearch.Feature.md, section 6)."
  type        = string
  default     = "claude-haiku-5-5"
}

variable "api_power" {
  description = "Lightsail container power: nano or micro."
  type        = string
  default     = "nano"

  validation {
    condition     = contains(["nano", "micro"], var.api_power)
    error_message = "api_power must be nano or micro."
  }
}

# Scan pipeline (docs/feature/SyncScaling.Feature.md)

# No defaults, for the same reason as api_image_tag. scripts/local/build-scan-images.ps1 prints one
# tag for all three images. Pass "" only before the first push; it skips that Lambda.
variable "job_orchestrator_image_tag" {
  description = "Tag of the JobOrchestrator image in ECR."
  type        = string
  nullable    = false
}

variable "olx_scraper_image_tag" {
  description = "Tag of the OlxScraper image in ECR."
  type        = string
  nullable    = false
}

variable "listing_publisher_image_tag" {
  description = "Tag of the ListingPublisher image in ECR."
  type        = string
  nullable    = false
}

variable "scraper_concurrency" {
  description = "Most OLX results pages loaded at once, across all scans (OlxScraper maximum concurrency)."
  type        = number
  default     = 4

  validation {
    condition     = var.scraper_concurrency >= 2 && var.scraper_concurrency <= 1000
    error_message = "scraper_concurrency must be 2 to 1000 (the SQS event source mapping limits)."
  }
}

variable "max_pages" {
  description = "Most result pages per scan. Null means all pages."
  type        = number
  default     = null

  validation {
    condition     = var.max_pages == null ? true : var.max_pages >= 1
    error_message = "max_pages must be at least 1, or null for all pages."
  }
}

variable "page_jitter_seconds" {
  description = "Random wait of 0 to this many seconds before each OLX page load, so parallel loads are not in step."
  type        = number
  default     = 5

  validation {
    condition     = var.page_jitter_seconds >= 0
    error_message = "page_jitter_seconds must not be negative."
  }
}

variable "scan_log_retention_days" {
  description = "Days the scan Lambdas' CloudWatch logs are kept. CloudWatch has no size cap, so retention is what bounds the stored volume."
  type        = number
  default     = 14

  validation {
    condition     = contains([1, 3, 5, 7, 14, 30, 60, 90], var.scan_log_retention_days)
    error_message = "scan_log_retention_days must be one of 1, 3, 5, 7, 14, 30, 60 or 90."
  }
}
