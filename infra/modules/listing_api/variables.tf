variable "name" {
  type = string
}

variable "region" {
  type = string
}

variable "power" {
  description = "Lightsail container power: nano or micro."
  type        = string
}

variable "image_tag" {
  description = "Tag of the API image in ECR. Empty skips the deployment."
  type        = string
}

variable "listings_table_name" {
  type = string
}

variable "listings_table_arn" {
  type = string
}

variable "scan_jobs_table_name" {
  type = string
}

variable "scan_jobs_table_arn" {
  type = string
}

variable "scan_queue_url" {
  description = "Orchestrator queue that POST /scan-job sends ScanRequested to."
  type        = string
}

variable "scan_queue_arn" {
  type = string
}

variable "cognito_issuer" {
  type = string
}

variable "listings_scope_prefix" {
  type = string
}

variable "searches_table_name" {
  type = string
}

variable "searches_table_arn" {
  type = string
}

variable "searches_scope_prefix" {
  type = string
}

variable "usage_table_name" {
  type = string
}

variable "usage_table_arn" {
  type = string
}

variable "search_images_bucket" {
  type = string
}

variable "search_images_bucket_arn" {
  type = string
}

variable "ai_model_id" {
  description = "Anthropic model id for AI search."
  type        = string
}

variable "anthropic_api_key_parameter" {
  description = "SSM SecureString with the Anthropic API key, created by hand (infra/README.md)."
  type        = string
}
