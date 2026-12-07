# ---------------------------------------------------------------- alert delivery
# Low-stock alerts go to an SNS topic with e-mail subscriptions. Each address must confirm the
# subscription e-mail AWS sends. Records that cannot be delivered land in a dead-letter queue and raise
# an alarm on the Landing Zone monitoring topic.

resource "aws_sns_topic" "alerts" {
  name              = "${local.name_prefix}-low-stock"
  kms_master_key_id = local.use_cmk ? local.data_kms_arn : "alias/aws/sns"

  depends_on = [terraform_data.landing_zone_contract]
}

data "aws_iam_policy_document" "alerts_topic" {
  statement {
    sid       = "OnlyThisAccountPublishes"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "AWS"
      identifiers = [aws_iam_role.alerts.arn]
    }
  }

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["sns:Publish", "sns:Subscribe"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts_topic.json
}

resource "aws_sns_topic_subscription" "email" {
  for_each = var.alert_emails

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = each.value
}

resource "aws_sqs_queue" "alerts_dlq" {
  name                      = "${local.name_prefix}-alerts-dlq"
  message_retention_seconds = var.alert_dlq_retention_days * 86400
  sqs_managed_sse_enabled   = local.use_cmk ? null : true
  kms_master_key_id         = local.use_cmk ? local.data_kms_arn : null

  depends_on = [terraform_data.landing_zone_contract]
}

resource "aws_cloudwatch_metric_alarm" "alerts_dlq" {
  count = var.enable_alarms ? 1 : 0

  alarm_name          = "${local.name_prefix}-alerts-dlq"
  alarm_description   = "Low-stock alert records could not be delivered"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.monitoring_topic_arn != null ? [local.monitoring_topic_arn] : []
  ok_actions          = local.monitoring_topic_arn != null ? [local.monitoring_topic_arn] : []

  dimensions = {
    QueueName = aws_sqs_queue.alerts_dlq.name
  }
}

resource "aws_cloudwatch_metric_alarm" "function_errors" {
  for_each = var.enable_alarms ? merge(
    { for k, f in aws_lambda_function.api : k => f.function_name },
    { alerts = aws_lambda_function.alerts.function_name },
  ) : {}

  alarm_name          = "${each.value}-errors"
  alarm_description   = "Function ${each.value} is failing"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 3
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.monitoring_topic_arn != null ? [local.monitoring_topic_arn] : []
  ok_actions          = local.monitoring_topic_arn != null ? [local.monitoring_topic_arn] : []

  dimensions = {
    FunctionName = each.value
  }
}
