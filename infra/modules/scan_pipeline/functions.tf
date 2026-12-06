locals {
  # Apart from local.functions, which refers to the queues: the queues' visibility timeouts use these.
  timeouts = {
    job-orchestrator = 60
    # One page: up to 3 loads of 60 s each, with two waits of up to 60 s between them.
    olx-scraper       = 360
    listing-publisher = 60
  }

  common_env = {
    # An empty URL until the API has a deployment; the functions fail their messages until then.
    LISTING_API_URL = var.listing_api_url
    # Client credentials for the Listings API.
    COGNITO_TOKEN_URL               = var.cognito_token_url
    COGNITO_CLIENT_ID               = aws_cognito_user_pool_client.sync.id
    COGNITO_CLIENT_SECRET_PARAMETER = aws_ssm_parameter.sync_client_secret.name
    COGNITO_SCOPE                   = join(" ", local.scopes)
  }

  # queue: the queue it reads. sends: the queues it writes to.
  functions = {
    job-orchestrator = {
      image_tag   = var.image_tags.job_orchestrator
      memory_size = 256
      timeout     = local.timeouts["job-orchestrator"]
      queue       = "orchestrator"
      batch_size  = 10
      concurrency = null
      sends       = ["scraper"]
      env = {
        SCRAPER_QUEUE_URL = aws_sqs_queue.scan["scraper"].url
      }
    }
    olx-scraper = {
      image_tag = var.image_tags.olx_scraper
      # Chromium needs memory.
      memory_size = 2048
      timeout     = local.timeouts["olx-scraper"]
      queue       = "scraper"
      batch_size  = 1
      concurrency = var.scraper_concurrency
      sends       = ["orchestrator", "publisher"]
      env = {
        ORCHESTRATOR_QUEUE_URL = aws_sqs_queue.scan["orchestrator"].url
        PUBLISHER_QUEUE_URL    = aws_sqs_queue.scan["publisher"].url
        # The scraper reads an empty MAX_PAGES as all pages.
        MAX_PAGES           = var.max_pages == null ? "" : tostring(var.max_pages)
        PAGE_JITTER_SECONDS = tostring(var.page_jitter_seconds)
      }
    }
    listing-publisher = {
      image_tag   = var.image_tags.listing_publisher
      memory_size = 256
      timeout     = local.timeouts["listing-publisher"]
      queue       = "publisher"
      batch_size  = 10
      concurrency = null
      sends       = []
      env         = {}
    }
  }

  # A function is created only once its image is pushed (scripts/local/build-scan-images.ps1 -Push).
  deployed = { for key, f in local.functions : key => f if f.image_tag != "" }
}

resource "aws_ecr_repository" "function" {
  for_each             = local.functions
  name                 = "${var.name}-${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
}

resource "aws_ecr_lifecycle_policy" "function" {
  for_each   = local.functions
  repository = aws_ecr_repository.function[each.key].name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 5 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 5
      }
      action = { type = "expire" }
    }]
  })
}

# Created here, not by Lambda on first run, so retention applies and destroy removes it.
resource "aws_cloudwatch_log_group" "function" {
  for_each          = local.functions
  name              = "/aws/lambda/${var.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "function" {
  for_each      = local.deployed
  function_name = "${var.name}-${each.key}"
  role          = aws_iam_role.function[each.key].arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.function[each.key].repository_url}:${each.value.image_tag}"
  architectures = ["x86_64"]
  memory_size   = each.value.memory_size
  timeout       = each.value.timeout

  logging_config {
    # JSON lines carry level, logger and request id, so Logs Insights can filter on them.
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.function[each.key].name
  }

  environment {
    variables = merge(local.common_env, each.value.env)
  }

  depends_on = [aws_iam_role_policy.function]
}

resource "aws_lambda_event_source_mapping" "function" {
  for_each         = local.deployed
  event_source_arn = aws_sqs_queue.scan[each.value.queue].arn
  function_name    = aws_lambda_function.function[each.key].arn
  batch_size       = each.value.batch_size
  # The handlers return the records they could not process; only those are delivered again.
  function_response_types = ["ReportBatchItemFailures"]

  dynamic "scaling_config" {
    for_each = each.value.concurrency == null ? [] : [each.value.concurrency]
    content {
      # At most this many scrapers load OLX pages at once, across all scans.
      maximum_concurrency = scaling_config.value
    }
  }
}
