# ---------------------------------------------------------------- functions
# Not attached to the VPC: they only call DynamoDB and SNS by IAM, and the web tier reaches the API
# function through the Lambda interface endpoint.
#   api      AUTH_MODE=alb  invoked by the web task; verifies the load balancer's signed token
#   api_jwt  AUTH_MODE=jwt  invoked only by API Gateway (optional); trusts the authorizer's claims
#   alerts   DynamoDB stream consumer that publishes low-stock alerts

data "archive_file" "functions" {
  type        = "zip"
  source_dir  = "${path.module}/.build/lambda"
  output_path = "${path.module}/.build/inventory.zip"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

locals {
  api_functions = merge(
    { api = "alb" },
    var.enable_http_api ? { api_jwt = "jwt" } : {},
  )
}

resource "aws_cloudwatch_log_group" "lambda" {

  for_each = local.api_functions

  name = "/aws/lambda/${local.name_prefix}-${replace(each.key, "_", "-")}"

  retention_in_days = var.log_retention_days

  kms_key_id = local.log_kms_arn
}

resource "aws_cloudwatch_log_group" "alerts" {
  name              = "/aws/lambda/${local.name_prefix}-alerts"
  retention_in_days = var.log_retention_days
  kms_key_id        = local.log_kms_arn
}

# ---- API role (shared by api and api_jwt: same data permissions)
resource "aws_iam_role" "api" {
  name               = "${local.name_prefix}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["*"]
  }

  statement {
    sid = "InventoryItems"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:DeleteItem",
      "dynamodb:Query",
      "dynamodb:BatchWriteItem",
    ]
    resources = [aws_dynamodb_table.inventory.arn]
  }

  dynamic "statement" {
    for_each = local.use_cmk ? [1] : []
    content {
      sid       = "DataKey"
      actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"]
      resources = [local.data_kms_arn]
    }
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  for_each = local.api_functions

  function_name = "${local.name_prefix}-${replace(each.key, "_", "-")}"
  role          = aws_iam_role.api.arn
  runtime       = "python3.13"
  handler       = "lambda_function.lambda_handler"
  architectures = [var.lambda_architecture]
  memory_size   = var.lambda_memory_mb
  timeout       = var.lambda_timeout_seconds

  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256

  reserved_concurrent_executions = var.lambda_reserved_concurrency
  kms_key_arn                    = local.data_kms_arn

  tracing_config {
    mode = "Active"
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.lambda[each.key].name
  }

  environment {
    variables = merge(
      {
        AUTH_MODE               = each.value
        TABLE_NAME              = aws_dynamodb_table.inventory.name
        MAX_PRODUCTS            = tostring(var.max_products)
        MOVEMENT_RETENTION_DAYS = tostring(var.movement_retention_days)
      },
      each.value == "alb" ? {
        ALB_ARN    = module.alb.arn
        ALB_REGION = var.primary_region
      } : {},
      each.value == "alb" && var.alb_key_url_template != "" ? { ALB_KEY_URL_TEMPLATE = var.alb_key_url_template } : {},
    )
  }

  depends_on = [aws_iam_role_policy.api, terraform_data.landing_zone_contract]
}

# ---- Alerts (stream consumer)
resource "aws_iam_role" "alerts" {
  name               = "${local.name_prefix}-alerts"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "alerts" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.alerts.arn}:*"]
  }

  statement {
    sid       = "ReadTheStream"
    actions   = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator"]
    resources = [aws_dynamodb_table.inventory.stream_arn]
  }

  statement {
    sid       = "PublishAlerts"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }

  statement {
    sid       = "FailedRecords"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.alerts_dlq.arn]
  }

  dynamic "statement" {
    for_each = local.use_cmk ? [1] : []
    content {
      sid       = "DataKey"
      actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"]
      resources = [local.data_kms_arn]
    }
  }
}

resource "aws_iam_role_policy" "alerts" {
  name   = "alerts"
  role   = aws_iam_role.alerts.id
  policy = data.aws_iam_policy_document.alerts.json
}

resource "aws_lambda_function" "alerts" {
  function_name = "${local.name_prefix}-alerts"
  role          = aws_iam_role.alerts.arn
  runtime       = "python3.13"
  handler       = "alerts.lambda_handler"
  architectures = [var.lambda_architecture]
  memory_size   = 128
  timeout       = 30

  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256

  kms_key_arn = local.data_kms_arn

  tracing_config {
    mode = "Active"
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.alerts.name
  }

  environment {
    variables = {
      ALERT_TOPIC_ARN = aws_sns_topic.alerts.arn
      CURRENCY_CODE   = var.currency_code
    }
  }

  depends_on = [aws_iam_role_policy.alerts, terraform_data.landing_zone_contract]
}

resource "aws_lambda_event_source_mapping" "alerts" {
  event_source_arn  = aws_dynamodb_table.inventory.stream_arn
  function_name     = aws_lambda_function.alerts.arn
  starting_position = "LATEST"

  batch_size                         = 10
  maximum_batching_window_in_seconds = 5
  maximum_retry_attempts             = 3
  bisect_batch_on_function_error     = true
  function_response_types            = ["ReportBatchItemFailures"]

  # Only product changes reach the function; the crossing test itself is in alerts.py
  filter_criteria {
    filter {
      pattern = jsonencode({
        eventName = ["MODIFY"]
        dynamodb  = { NewImage = { entity = { S = ["PRODUCT"] } } }
      })
    }
  }

  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.alerts_dlq.arn
    }
  }

  depends_on = [aws_iam_role_policy.alerts]
}
