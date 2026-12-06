output "repository_urls" {
  description = "ECR repository of each function: job-orchestrator, olx-scraper, listing-publisher."
  value       = { for key, repo in aws_ecr_repository.function : key => repo.repository_url }
}

output "function_names" {
  value = { for key, f in aws_lambda_function.function : key => f.function_name }
}

output "queue_urls" {
  value = { for key, q in aws_sqs_queue.scan : key => q.url }
}

output "orchestrator_queue_arn" {
  value = aws_sqs_queue.scan["orchestrator"].arn
}

output "cognito_client_id" {
  value = aws_cognito_user_pool_client.sync.id
}

output "cognito_client_secret_parameter" {
  description = "SSM SecureString holding the scan pipeline client's secret."
  value       = aws_ssm_parameter.sync_client_secret.name
}
