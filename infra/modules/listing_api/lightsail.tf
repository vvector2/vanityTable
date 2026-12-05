resource "aws_lightsail_container_service" "api" {
  name  = "${var.name}-listings-api"
  power = var.power
  scale = 1

  private_registry_access {
    ecr_image_puller_role {
      is_active = true
    }
  }
}

# Skipped until the first image is pushed (scripts/local/build-api-image.ps1 -Push).
resource "aws_lightsail_container_service_deployment_version" "api" {
  count        = var.image_tag == "" ? 0 : 1
  service_name = aws_lightsail_container_service.api.name

  container {
    container_name = "api"
    image          = "${aws_ecr_repository.api.repository_url}:${var.image_tag}"

    environment = {
      TABLE_NAME            = var.listings_table_name
      AWS_REGION            = var.region
      AWS_ACCESS_KEY_ID     = aws_iam_access_key.api.id
      AWS_SECRET_ACCESS_KEY = aws_iam_access_key.api.secret
      SCAN_JOBS_TABLE_NAME  = var.scan_jobs_table_name
      SEARCHES_TABLE_NAME   = var.searches_table_name
      SCAN_FUNCTION_NAME    = var.sync_function_name
      USAGE_TABLE_NAME      = var.usage_table_name
      IMAGES_BUCKET         = var.search_images_bucket
      # AI search with Claude; the key is read from SSM on the first chat call.
      AI_PROVIDER                 = "anthropic"
      AI_MODEL_ID                 = var.ai_model_id
      ANTHROPIC_API_KEY_PARAMETER = var.anthropic_api_key_parameter
      # The UI calls the API through CloudFront on its own origin, so CORS stays off.
      ALLOWED_ORIGINS = ""
      # Every endpoint but /health needs a Cognito access token from this pool.
      COGNITO_ISSUER                = var.cognito_issuer
      COGNITO_SCOPE_PREFIX          = var.listings_scope_prefix
      COGNITO_SEARCHES_SCOPE_PREFIX = var.searches_scope_prefix
    }

    ports = {
      "8000" = "HTTP"
    }
  }

  public_endpoint {
    container_name = "api"
    container_port = 8000

    health_check {
      path                = "/health"
      success_codes       = "200"
      interval_seconds    = 10
      timeout_seconds     = 5
      healthy_threshold   = 2
      unhealthy_threshold = 3
    }
  }

  # The pull permission must be in place before Lightsail fetches the image.
  depends_on = [aws_ecr_repository_policy.api]
}
