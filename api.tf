# ---------------------------------------------------------------- optional programmatic API
# A second copy of the function (AUTH_MODE=jwt), behind an HTTP API with a Cognito JWT authorizer. Off by default: the web tier already
# authenticates users. Clients obtain an ID token from the same pool (authorization code flow).

locals {
  api_routes = [
    "GET /api/v1/products",
    "POST /api/v1/products",
    "GET /api/v1/products/low-stock",
    "GET /api/v1/summary",
    "GET /api/v1/products/{product_id}",
    "PUT /api/v1/products/{product_id}",
    "DELETE /api/v1/products/{product_id}",
    "POST /api/v1/products/{product_id}/restock",
    "POST /api/v1/products/{product_id}/sale",
    "GET /api/v1/products/{product_id}/history",
  ]
}

resource "aws_apigatewayv2_api" "this" {
  count = var.enable_http_api ? 1 : 0

  name          = "${local.name_prefix}-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  count = var.enable_http_api ? 1 : 0

  api_id           = aws_apigatewayv2_api.this[0].id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = "https://cognito-idp.${var.primary_region}.amazonaws.com/${aws_cognito_user_pool.this.id}"
    audience = [aws_cognito_user_pool_client.alb.id]
  }
}

resource "aws_apigatewayv2_integration" "api" {
  count = var.enable_http_api ? 1 : 0

  api_id                 = aws_apigatewayv2_api.this[0].id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api["api_jwt"].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "routes" {
  for_each = var.enable_http_api ? toset(local.api_routes) : toset([])

  api_id             = aws_apigatewayv2_api.this[0].id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.api[0].id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito[0].id
}

resource "aws_cloudwatch_log_group" "api" {
  count = var.enable_http_api ? 1 : 0

  name              = "/aws/apigateway/${local.name_prefix}-api"
  retention_in_days = var.log_retention_days
  kms_key_id        = local.log_kms_arn
}

resource "aws_apigatewayv2_stage" "default" {
  count = var.enable_http_api ? 1 : 0

  api_id      = aws_apigatewayv2_api.this[0].id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = var.api_throttle_rate
    throttling_burst_limit = var.api_throttle_burst
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api[0].arn
    format = jsonencode({
      requestId    = "$context.requestId"
      routeKey     = "$context.routeKey"
      status       = "$context.status"
      latency      = "$context.responseLatency"
      sourceIp     = "$context.identity.sourceIp"
      errorMessage = "$context.error.message"
    })
  }
}

resource "aws_lambda_permission" "api" {
  count = var.enable_http_api ? 1 : 0

  statement_id  = "AllowHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api["api_jwt"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this[0].execution_arn}/*/*"
}
