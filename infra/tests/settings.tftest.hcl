# Checks the infrastructure's settings without an AWS account: a mock apply in memory.
#   cd infra && terraform init -backend=false && terraform test
# AWS's own answers (and the policies it builds from the statements here) are proved only
# by a real deploy; see docs/PROGRESS.md, "not tested live yet".

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }
  mock_data "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:ap-south-1:123456789012:receipt-lens-alerts"
    }
  }
  mock_resource "aws_s3_bucket" {
    defaults = {
      bucket_regional_domain_name = "receipt-lens-photos-0a1b2c3d.s3.ap-south-1.amazonaws.com"
      arn                         = "arn:aws:s3:::receipt-lens-photos-0a1b2c3d"
    }
  }
  mock_resource "aws_cognito_user_pool" {
    defaults = {
      id  = "ap-south-1_Example1"
      arn = "arn:aws:cognito-idp:ap-south-1:123456789012:userpool/ap-south-1_Example1"
    }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:ap-south-1:123456789012:log-group:example"
    }
  }
  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:ap-south-1:123456789012:example"
    }
  }
  mock_resource "aws_ssm_parameter" {
    defaults = {
      arn = "arn:aws:ssm:ap-south-1:123456789012:parameter/example"
    }
  }
  mock_resource "aws_dynamodb_table" {
    defaults = {
      arn = "arn:aws:dynamodb:ap-south-1:123456789012:table/example"
    }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::123456789012:distribution/EXAMPLE"
      domain_name = "d111111abcdef8.cloudfront.net"
    }
  }
  mock_resource "aws_apigatewayv2_api" {
    defaults = {
      api_endpoint  = "https://abc123.execute-api.ap-south-1.amazonaws.com"
      execution_arn = "arn:aws:execute-api:ap-south-1:123456789012:abc123"
    }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::123456789012:function/receipt-lens-app-routes"
    }
  }
  mock_resource "aws_lambda_function" {
    defaults = {
      arn        = "arn:aws:lambda:ap-south-1:123456789012:function:example"
      invoke_arn = "arn:aws:apigateway:ap-south-1:lambda:path/example"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/example"
    }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:ap-south-1:123456789012:rule/example"
    }
  }
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }
}

variables {
  lambda_zip = "app-routes.js" # any file: only its hash is used here
}

run "website_headers" {
  command = apply

  assert {
    condition     = local.csp == "base-uri 'none'; connect-src 'self' https://receipt-lens-photos-0a1b2c3d.s3.ap-south-1.amazonaws.com https://cognito-idp.ap-south-1.amazonaws.com; default-src 'self'; font-src 'self'; form-action 'self'; frame-ancestors 'none'; img-src 'self' blob: data: https://receipt-lens-photos-0a1b2c3d.s3.ap-south-1.amazonaws.com https://cognito-idp.ap-south-1.amazonaws.com; object-src 'none'; script-src 'self'; style-src 'self' 'sha256-38RhXrc7EdReTKsOm23ZPOCUgniTUUcjky8QOOrQx6o=' 'sha256-gYiS/BvZvRcK27JIXTuwhZ3hs2+VJ1X+2gUlE+farlg='"
    error_message = "The CSP differs from web/csp.json with the photo and sign-in hosts: ${local.csp}"
  }

  assert {
    condition     = one(aws_s3_bucket_cors_configuration.photos.cors_rule).allowed_origins == toset(["https://d111111abcdef8.cloudfront.net"])
    error_message = "The photo bucket must answer the website's address only."
  }
}

run "roles_and_functions" {
  command = apply

  assert {
    condition     = alltrue([for r in aws_iam_role.functions : r.permissions_boundary == "arn:aws:iam::123456789012:policy/receipt-lens-boundary"])
    error_message = "Every role must carry the permissions boundary."
  }

  assert {
    condition     = alltrue([for r in aws_iam_role.functions : startswith(r.name, "receipt-lens-app-")])
    error_message = "The deploy role may only make roles named receipt-lens-app-*."
  }

  assert {
    condition     = alltrue([for f in aws_lambda_function.functions : f.architectures == tolist(["arm64"]) && f.runtime == "python3.14"])
    error_message = "Functions run on arm64 with python3.14."
  }

  assert {
    condition     = alltrue([for g in aws_cloudwatch_log_group.functions : g.retention_in_days == 14]) && aws_cloudwatch_log_group.api_access.retention_in_days == 14
    error_message = "Logs are kept 14 days."
  }

  assert {
    condition     = aws_lambda_event_source_mapping.worker.batch_size == 1 && one(aws_lambda_event_source_mapping.worker.scaling_config).maximum_concurrency == 5 && contains(aws_lambda_event_source_mapping.worker.function_response_types, "ReportBatchItemFailures")
    error_message = "The worker takes one message at a time, at most 5 at once, and reports failures."
  }

  assert {
    condition     = aws_sqs_queue.bills.visibility_timeout_seconds == 360 && jsondecode(aws_sqs_queue.bills.redrive_policy).maxReceiveCount == 5
    error_message = "Visibility 360 s and the dead-letter queue after 5 receives."
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.all) <= 10
    error_message = "The free tier covers 10 alarms."
  }

  assert {
    condition     = one(aws_apigatewayv2_stage.default.default_route_settings).throttling_rate_limit == 20 && one([for r in aws_apigatewayv2_stage.default.route_settings : r if r.route_key == "POST /api/guest"]).throttling_rate_limit == 1
    error_message = "The API is throttled at 20 a second, new guests at 1 a second."
  }

  assert {
    condition     = toset(keys(aws_apigatewayv2_route.public)) == toset(["GET /api/health", "GET /api/status", "POST /api/guest"]) && aws_apigatewayv2_route.signed_in.authorization_type == "JWT"
    error_message = "Only health, status and new guests are public."
  }

  assert {
    condition     = one([for r in aws_s3_bucket_lifecycle_configuration.photos.rule : r if r.id == "guest-photos-expire"]).expiration[0].days == 1
    error_message = "Guest photos expire after one day."
  }
}

run "global_model_permissions" {
  command = apply

  assert {
    condition     = local.foundation_model == "amazon.nova-2-lite-v1:0" && local.profile_arn == "arn:aws:bedrock:ap-south-1:123456789012:inference-profile/global.amazon.nova-2-lite-v1:0"
    error_message = "The global profile and its model."
  }

  assert {
    condition = toset(flatten([for s in data.aws_iam_policy_document.worker.statement : s.resources if s.actions == toset(["bedrock:InvokeModel"])])) == toset([
      "arn:aws:bedrock:ap-south-1:123456789012:inference-profile/global.amazon.nova-2-lite-v1:0",
      "arn:aws:bedrock:*::foundation-model/amazon.nova-2-lite-v1:0",
      "arn:aws:bedrock:::foundation-model/amazon.nova-2-lite-v1:0",
    ])
    error_message = "The worker may call the global profile, and the model only through it."
  }

  assert {
    condition     = jsondecode(aws_ssm_parameter.config.value) == { model_id = "global.amazon.nova-2-lite-v1:0", tool_choice = "tool" }
    error_message = "The app's config names the same model."
  }
}

run "model_in_mumbai_permissions" {
  command = apply

  variables {
    model_id = "amazon.nova-lite-v1:0"
  }

  assert {
    condition     = toset(flatten([for s in data.aws_iam_policy_document.worker.statement : s.resources if s.actions == toset(["bedrock:InvokeModel"])])) == toset(["arn:aws:bedrock:ap-south-1::foundation-model/amazon.nova-lite-v1:0"])
    error_message = "A model served in Mumbai needs only that model."
  }
}

run "only_nova_models" {
  command = plan

  variables {
    model_id = "global.anthropic.claude-sonnet-4-5-v1:0"
  }

  expect_failures = [var.model_id]
}
