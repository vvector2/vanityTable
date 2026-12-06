data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "function" {
  for_each           = local.functions
  name               = "${var.name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "function" {
  for_each = local.functions

  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.function[each.key].arn}:*"]
  }

  # SecureString with the AWS managed key: its key policy already allows decrypt via SSM.
  statement {
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.sync_client_secret.arn]
  }

  # What the event source mapping needs to read its queue.
  statement {
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"]
    resources = [aws_sqs_queue.scan[each.value.queue].arn]
  }

  dynamic "statement" {
    for_each = length(each.value.sends) > 0 ? [each.value.sends] : []
    content {
      actions   = ["sqs:SendMessage"]
      resources = [for queue in statement.value : aws_sqs_queue.scan[queue].arn]
    }
  }
}

resource "aws_iam_role_policy" "function" {
  for_each = local.functions
  role     = aws_iam_role.function[each.key].id
  policy   = data.aws_iam_policy_document.function[each.key].json
}
