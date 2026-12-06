# Frontend

output "ui_url" {
  value = module.frontend.url
}

output "ui_bucket" {
  value = module.frontend.bucket
}

output "ui_distribution_id" {
  value = module.frontend.distribution_id
}

output "cognito_ui_client_id" {
  value = module.frontend.cognito_client_id
}

output "cognito_local_client_id" {
  description = "Sign-in client for the UI on localhost (launch.ps1, tests/e2e UI_CLIENT_ID); null without dev_callback_urls."
  value       = module.common.cognito_local_client_id
}

output "cognito_domain_url" {
  value = module.common.cognito_domain_url
}

output "cognito_issuer" {
  description = "Token issuer: the UI's OIDC authority and the API's COGNITO_ISSUER."
  value       = module.common.cognito_issuer
}

output "cognito_token_url" {
  value = module.common.cognito_token_url
}

output "listings_scope_prefix" {
  value = module.common.listings_scope_prefix
}

output "searches_scope_prefix" {
  value = module.common.searches_scope_prefix
}

output "searches_table_name" {
  value = module.common.searches_table_name
}

output "cognito_admin_client_id" {
  value = module.common.cognito_admin_client_id
}

output "cognito_admin_client_secret_parameter" {
  value = module.common.cognito_admin_client_secret_parameter
}

# Listings API

output "api_repository_url" {
  value = module.listing_api.repository_url
}

output "api_url" {
  description = "Lightsail public endpoint. The UI reaches it through CloudFront at <ui_url>/api/."
  value       = module.listing_api.url
}


# Scan pipeline

output "job_orchestrator_repository_url" {
  value = module.scan_pipeline.repository_urls["job-orchestrator"]
}

output "olx_scraper_repository_url" {
  value = module.scan_pipeline.repository_urls["olx-scraper"]
}

output "listing_publisher_repository_url" {
  value = module.scan_pipeline.repository_urls["listing-publisher"]
}

output "scan_function_names" {
  value = module.scan_pipeline.function_names
}

output "scan_queue_url" {
  description = "Orchestrator queue; POST /scan-job sends ScanRequested here."
  value       = module.scan_pipeline.queue_urls["orchestrator"]
}

# Named "sync" from before the scan pipeline; read by scripts/local/cognito-settings.ps1.
output "sync_cognito_client_id" {
  value = module.scan_pipeline.cognito_client_id
}

output "sync_cognito_client_secret_parameter" {
  value = module.scan_pipeline.cognito_client_secret_parameter
}

# Common

output "listings_table_name" {
  value = module.common.listings_table_name
}
