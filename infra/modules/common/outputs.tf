locals {
  cognito_domain_url = "https://${aws_cognito_user_pool_domain.main.domain}.auth.${data.aws_region.current.region}.amazoncognito.com"
}

output "listings_table_name" {
  value = aws_dynamodb_table.listings.name
}

output "listings_table_arn" {
  value = aws_dynamodb_table.listings.arn
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "cognito_issuer" {
  description = "JWT issuer the API checks tokens against."
  value       = "https://${aws_cognito_user_pool.main.endpoint}"
}

output "cognito_domain_url" {
  value = local.cognito_domain_url
}

output "cognito_token_url" {
  value = "${local.cognito_domain_url}/oauth2/token"
}

output "listings_scope_prefix" {
  description = "Resource server identifier; scopes are <prefix>/read, /decide, /create and /admin."
  value       = aws_cognito_resource_server.listings.identifier
}

output "searches_scope_prefix" {
  description = "Resource server identifier; scopes are <prefix>/read and /write."
  value       = aws_cognito_resource_server.searches.identifier
}

output "cognito_admin_client_id" {
  value = aws_cognito_user_pool_client.admin.id
}

output "cognito_admin_client_secret_parameter" {
  description = "SSM SecureString holding the admin client's secret."
  value       = aws_ssm_parameter.admin_client_secret.name
}

output "scan_jobs_table_name" {
  value = aws_dynamodb_table.scan_jobs.name
}

output "scan_jobs_table_arn" {
  value = aws_dynamodb_table.scan_jobs.arn
}

output "searches_table_name" {
  value = aws_dynamodb_table.searches.name
}

output "searches_table_arn" {
  value = aws_dynamodb_table.searches.arn
}

output "usage_table_name" {
  value = aws_dynamodb_table.usage.name
}

output "usage_table_arn" {
  value = aws_dynamodb_table.usage.arn
}

output "search_images_bucket" {
  value = aws_s3_bucket.search_images.bucket
}

output "search_images_bucket_arn" {
  value = aws_s3_bucket.search_images.arn
}

output "cognito_local_client_id" {
  description = "Sign-in client for the UI run on localhost; null when local_callback_urls is empty."
  value       = one(aws_cognito_user_pool_client.local[*].id)
}
