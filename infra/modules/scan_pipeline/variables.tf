variable "name" {
  type = string
}

variable "image_tags" {
  description = "Tag of each function's image in its ECR repository. An empty tag skips that function."
  type = object({
    job_orchestrator  = string
    olx_scraper       = string
    listing_publisher = string
  })
}

variable "scraper_concurrency" {
  description = "Most OlxScraper invocations at once (event source mapping maximum concurrency, 2 to 1000)."
  type        = number
}

variable "max_pages" {
  description = "Most result pages per scan. Null means all pages."
  type        = number
}

variable "page_jitter_seconds" {
  description = "Random wait of 0 to this many seconds before each page load."
  type        = number
}

variable "log_retention_days" {
  description = "Days the Lambdas' CloudWatch logs are kept."
  type        = number
}

variable "listing_api_url" {
  description = "Base URL of the Listings API. Empty until the API has a deployment."
  type        = string
}

variable "cognito_user_pool_id" {
  type = string
}

variable "cognito_token_url" {
  type = string
}

variable "listings_scope_prefix" {
  type = string
}

variable "searches_scope_prefix" {
  type = string
}
