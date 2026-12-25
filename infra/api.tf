# The HTTP API. Its JWT authorizer turns away missing, bad and expired sign-ins before the
# function runs, which costs nothing. Only three routes are public.

resource "aws_apigatewayv2_api" "main" {
  name          = local.name
  description   = "Receipt Lens API, reached through CloudFront"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.main.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  # Cognito access tokens carry client_id rather than aud; API Gateway checks either.
  jwt_configuration {
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.main.id}"
    audience = [aws_cognito_user_pool_client.member.id, aws_cognito_user_pool_client.guest.id]
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.main.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.functions["api"].invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 10000
}

locals {
  public_routes = toset(["GET /api/health", "GET /api/status", "POST /api/guest"])
}

resource "aws_apigatewayv2_route" "public" {
  #checkov:skip=CKV_AWS_309:Public on purpose: the deploy check, the status page and starting a guest session. The guest route has its own throttle and limits.
  for_each = local.public_routes

  api_id             = aws_apigatewayv2_api.main.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "NONE"
}

resource "aws_apigatewayv2_route" "signed_in" {
  api_id             = aws_apigatewayv2_api.main.id
  route_key          = "ANY /api/{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

# Access logs: which route, what status, how long. No addresses, no tokens, no bodies.
resource "aws_cloudwatch_log_group" "api_access" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.main.id
  name        = "$default"
  auto_deploy = true

  # 20 requests a second (bursts of 40) for the whole app, so the API cannot use up the
  # account's Lambda concurrency and starve the worker; new guests 1 a second (bursts of 5).
  default_route_settings {
    throttling_rate_limit  = 20
    throttling_burst_limit = 40
  }

  route_settings {
    route_key              = "POST /api/guest"
    throttling_rate_limit  = 1
    throttling_burst_limit = 5
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_access.arn
    format = jsonencode({
      requestId        = "$context.requestId"
      routeKey         = "$context.routeKey"
      status           = "$context.status"
      latencyMs        = "$context.responseLatency"
      integrationError = "$context.integrationErrorMessage"
      authorizerError  = "$context.authorizer.error"
    })
  }

  depends_on = [aws_apigatewayv2_route.public, aws_apigatewayv2_route.signed_in]
}
