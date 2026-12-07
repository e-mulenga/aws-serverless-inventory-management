locals {
  svc       = values(var.services)
  functions = concat(values(var.lambda_function_names), [var.alerts_function_name])
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = "${var.name_prefix}-platform"

  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 12, height = 6
        properties = {
          title  = "Requests and 5xx per service"
          region = var.region
          view   = "timeSeries"
          stat   = "Sum"
          period = 60
          metrics = concat(
            [for s in local.svc : ["AWS/ApplicationELB", "RequestCount", "LoadBalancer", var.alb_arn_suffix, "TargetGroup", s.tg_arn_suffix, { label = "${s.name} requests" }]],
            [for s in local.svc : ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", var.alb_arn_suffix, "TargetGroup", s.tg_arn_suffix, { label = "${s.name} 5xx" }]],
          )
        }
      },
      {
        type = "metric", x = 12, y = 0, width = 12, height = 6
        properties = {
          title  = "Target response time (average)"
          region = var.region
          view   = "timeSeries"
          stat   = "Average"
          period = 60
          metrics = [
            for s in local.svc :
            ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", var.alb_arn_suffix, "TargetGroup", s.tg_arn_suffix, { label = s.name }]
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6
        properties = {
          title  = "ECS CPU utilisation"
          region = var.region
          view   = "timeSeries"
          stat   = "Average"
          period = 60
          metrics = [
            for s in local.svc :
            ["AWS/ECS", "CPUUtilization", "ClusterName", var.cluster_name, "ServiceName", s.name, { label = s.name }]
          ]
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 12, height = 6
        properties = {
          title  = "ECS memory utilisation"
          region = var.region
          view   = "timeSeries"
          stat   = "Average"
          period = 60
          metrics = [
            for s in local.svc :
            ["AWS/ECS", "MemoryUtilization", "ClusterName", var.cluster_name, "ServiceName", s.name, { label = s.name }]
          ]
        }
      },
      {
        type = "metric", x = 0, y = 12, width = 12, height = 6
        properties = {
          title  = "Functions: invocations, errors, throttles"
          region = var.region
          view   = "timeSeries"
          stat   = "Sum"
          period = 60
          metrics = concat(
            [for n in local.functions : ["AWS/Lambda", "Invocations", "FunctionName", n]],
            [for n in local.functions : ["AWS/Lambda", "Errors", "FunctionName", n]],
            [for n in local.functions : ["AWS/Lambda", "Throttles", "FunctionName", n]],
          )
        }
      },
      {
        type = "metric", x = 12, y = 12, width = 12, height = 6
        properties = {
          title   = "Function duration (p95, ms)"
          region  = var.region
          view    = "timeSeries"
          stat    = "p95"
          period  = 60
          metrics = [for n in local.functions : ["AWS/Lambda", "Duration", "FunctionName", n]]
        }
      },
      {
        type = "metric", x = 0, y = 18, width = 12, height = 6
        properties = {
          title  = "Inventory table: consumed capacity and throttled requests"
          region = var.region
          view   = "timeSeries"
          stat   = "Sum"
          period = 300
          metrics = [
            ["AWS/DynamoDB", "ConsumedReadCapacityUnits", "TableName", var.table_name],
            ["AWS/DynamoDB", "ConsumedWriteCapacityUnits", "TableName", var.table_name],
            ["AWS/DynamoDB", "ThrottledRequests", "TableName", var.table_name],
          ]
        }
      },
      {
        type = "metric", x = 12, y = 18, width = 12, height = 6
        properties = {
          title  = "Failed alert records waiting in the dead-letter queue"
          region = var.region
          view   = "timeSeries"
          stat   = "Maximum"
          period = 300
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.dlq_name],
          ]
        }
      },
    ]
  })
}
