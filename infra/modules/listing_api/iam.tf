# Lightsail containers have no IAM role, so the API signs DynamoDB calls with this user's keys.
resource "aws_iam_user" "api" {
  name = "${var.name}-listings-api"
}

data "aws_iam_policy_document" "api" {
  statement {
    actions = [
      "dynamodb:Query",
      "dynamodb:GetItem",
      "dynamodb:UpdateItem",
      "dynamodb:PutItem",
      "dynamodb:DeleteItem",
      # DELETE /searches/{id} removes the search's listings in batches.
      "dynamodb:BatchWriteItem",
    ]
    resources = [
      var.listings_table_arn,
      "${var.listings_table_arn}/index/*",
      var.scan_jobs_table_arn,
      "${var.scan_jobs_table_arn}/index/*",
      var.searches_table_arn,
      "${var.searches_table_arn}/index/*",
    ]
  }

  # AI search: token counters per user and day (reserve, then correct).
  statement {
    actions   = ["dynamodb:UpdateItem", "dynamodb:GetItem"]
    resources = [var.usage_table_arn]
  }

  # Reference images: stored on create, deleted with the search; GetObject signs presigned URLs.
  statement {
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"]
    resources = ["${var.search_images_bucket_arn}/searches/*"]
  }

  # The Anthropic API key. SecureString with the AWS managed key, which SSM decrypts for any
  # principal allowed to read the parameter, so no kms statement is needed.
  statement {
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.anthropic_api_key_parameter}"]
  }

  # POST /scan-job starts a sync run with an async invoke.
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = ["arn:aws:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:${var.sync_function_name}"]
  }
}

data "aws_caller_identity" "current" {}

resource "aws_iam_user_policy" "api" {
  user   = aws_iam_user.api.name
  policy = data.aws_iam_policy_document.api.json
}

# The secret ends up in the Terraform state, which is why the state bucket must stay private.
resource "aws_iam_access_key" "api" {
  user = aws_iam_user.api.name
}
