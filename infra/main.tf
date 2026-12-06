# One root module, one state per environment (environments/); each part of the app is a child module.
# See docs/awsArchitecture.md, section Terraform.

locals {
  # Built here, not read from module.scan_pipeline: scan_pipeline already depends on listing_api,
  # and listing_api needs the orchestrator queue to start scans. Matches modules/scan_pipeline/sqs.tf.
  scan_queue_name = "${var.name}-scan-orchestrator"
  scan_queue_arn  = "arn:aws:sqs:${var.region}:${var.aws_account_id}:${local.scan_queue_name}"
  scan_queue_url  = "https://sqs.${var.region}.amazonaws.com/${var.aws_account_id}/${local.scan_queue_name}"
}

module "common" {
  source = "./modules/common"

  name                = var.name
  local_callback_urls = var.dev_callback_urls
}

module "listing_api" {
  source = "./modules/listing_api"

  name                  = var.name
  region                = var.region
  power                 = var.api_power
  image_tag             = var.api_image_tag
  listings_table_name   = module.common.listings_table_name
  listings_table_arn    = module.common.listings_table_arn
  scan_jobs_table_name  = module.common.scan_jobs_table_name
  scan_jobs_table_arn   = module.common.scan_jobs_table_arn
  searches_table_name   = module.common.searches_table_name
  searches_table_arn    = module.common.searches_table_arn
  scan_queue_url        = local.scan_queue_url
  scan_queue_arn        = local.scan_queue_arn
  cognito_issuer        = module.common.cognito_issuer
  listings_scope_prefix = module.common.listings_scope_prefix
  searches_scope_prefix = module.common.searches_scope_prefix

  usage_table_name            = module.common.usage_table_name
  usage_table_arn             = module.common.usage_table_arn
  search_images_bucket        = module.common.search_images_bucket
  search_images_bucket_arn    = module.common.search_images_bucket_arn
  ai_model_id                 = var.ai_model_id
  anthropic_api_key_parameter = "/${var.name}/ai/anthropic-api-key"
}

module "frontend" {
  source = "./modules/frontend"

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  name                  = var.name
  custom_domain         = var.custom_domain
  api_origin_domain     = module.listing_api.origin_domain
  cognito_user_pool_id  = module.common.cognito_user_pool_id
  listings_scope_prefix = module.common.listings_scope_prefix
  searches_scope_prefix = module.common.searches_scope_prefix
}

# Was module "sync_job": keeps the Cognito machine client and its SSM secret (and so the
# SYNC_CLIENT_SECRET of the e2e test). The old Lambda, its ECR repository, role and the
# 30-minute EventBridge rule are destroyed.
moved {
  from = module.sync_job
  to   = module.scan_pipeline
}

module "scan_pipeline" {
  source = "./modules/scan_pipeline"

  name = var.name
  image_tags = {
    job_orchestrator  = var.job_orchestrator_image_tag
    olx_scraper       = var.olx_scraper_image_tag
    listing_publisher = var.listing_publisher_image_tag
  }
  scraper_concurrency = var.scraper_concurrency
  max_pages           = var.max_pages
  page_jitter_seconds = var.page_jitter_seconds
  log_retention_days  = var.scan_log_retention_days
  # Empty until the API has a deployment to receive the calls.
  listing_api_url       = var.api_image_tag == "" ? "" : module.listing_api.url
  cognito_user_pool_id  = module.common.cognito_user_pool_id
  cognito_token_url     = module.common.cognito_token_url
  listings_scope_prefix = module.common.listings_scope_prefix
  searches_scope_prefix = module.common.searches_scope_prefix
}
