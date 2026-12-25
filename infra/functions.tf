# Three functions from one zip, each with its own role. arm64 costs less per second than x86.

locals {
  functions = {
    api = {
      description = "Receipt Lens API behind CloudFront"
      memory      = 512
      timeout     = 10
    }
    worker = {
      description = "Reads each uploaded bill with Bedrock"
      memory      = 1024
      timeout     = 60
    }
    janitor = {
      description = "Hourly: removes expired guests, fails stuck bills, clears stopped uploads"
      memory      = 256
      timeout     = 300
    }
  }

  # Resource names only: tunable values live in the config parameter.
  lambda_environment = {
    BILLS_TABLE                  = aws_dynamodb_table.bills.name
    COUNTERS_TABLE               = aws_dynamodb_table.counters.name
    PHOTO_BUCKET                 = aws_s3_bucket.photos.id
    QUEUE_URL                    = aws_sqs_queue.bills.url
    DLQ_URL                      = aws_sqs_queue.dead_letters.url
    USER_POOL_ID                 = aws_cognito_user_pool.main.id
    GUEST_CLIENT_ID              = aws_cognito_user_pool_client.guest.id
    MEMBER_CLIENT_ID             = aws_cognito_user_pool_client.member.id
    CONFIG_PARAMETER             = aws_ssm_parameter.config.name
    FAULT_PARAMETER              = aws_ssm_parameter.fault_injection.name
    ORIGIN_SECRET_PARAMETER      = aws_ssm_parameter.origin_secret.name
    POWERTOOLS_LOG_LEVEL         = "INFO"
    POWERTOOLS_METRICS_NAMESPACE = "ReceiptLens"
  }
}

resource "aws_cloudwatch_log_group" "functions" {
  for_each = local.functions

  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "functions" {
  for_each = local.functions

  name                 = "${local.name}-app-${each.key}"
  description          = "Runs the ${each.key} function"
  assume_role_policy   = data.aws_iam_policy_document.lambda_trust.json
  permissions_boundary = local.boundary_arn
}

resource "aws_iam_role_policy" "functions" {
  for_each = local.functions

  name   = "${local.name}-${each.key}"
  role   = aws_iam_role.functions[each.key].id
  policy = local.function_policies[each.key]
}

resource "aws_lambda_function" "functions" {
  for_each = local.functions

  function_name    = "${local.name}-${each.key}"
  description      = each.value.description
  role             = aws_iam_role.functions[each.key].arn
  runtime          = "python3.14"
  architectures    = ["arm64"]
  handler          = "receipt_lens.handlers.${each.key}.handler"
  filename         = var.lambda_zip
  source_code_hash = filebase64sha256(var.lambda_zip)
  memory_size      = each.value.memory
  timeout          = each.value.timeout

  environment {
    variables = local.lambda_environment
  }

  tracing_config {
    mode = "Active"
  }

  logging_config {
    log_format = "Text" # Powertools already writes one JSON object per line
    log_group  = aws_cloudwatch_log_group.functions[each.key].name
  }

  depends_on = [aws_iam_role_policy.functions]
}

# The worker takes one message at a time, at most 5 at once, and reports which failed.
resource "aws_lambda_event_source_mapping" "worker" {
  event_source_arn        = aws_sqs_queue.bills.arn
  function_name           = aws_lambda_function.functions["worker"].arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 5
  }
}

resource "aws_cloudwatch_event_rule" "janitor" {
  name                = "${local.name}-janitor-hourly"
  description         = "Runs the janitor every hour"
  schedule_expression = "rate(1 hour)"
}

resource "aws_cloudwatch_event_target" "janitor" {
  rule = aws_cloudwatch_event_rule.janitor.name
  arn  = aws_lambda_function.functions["janitor"].arn
}

resource "aws_lambda_permission" "janitor_schedule" {
  statement_id  = "HourlySchedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.functions["janitor"].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.janitor.arn
}

# Only this API may call the API function.
resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "HttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.functions["api"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.main.execution_arn}/*/*"
}
