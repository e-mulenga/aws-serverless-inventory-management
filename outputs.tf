output "cluster_name" {
  value = aws_ecs_cluster.this.name
}

output "services" {
  description = "Per service: ECS service name and container name (used by the pipeline)"
  value       = { web = { service = module.web.service_name, container = "web" } }
}

output "alb_dns_name" {
  value = module.alb.dns_name
}

output "app_url" {
  description = "URL of the application (sign-in required)"
  value       = local.app_fqdn != null ? "https://${local.app_fqdn}" : "https://${module.alb.dns_name}"
}

output "ecr_repository_url" {
  description = "Landing Zone shared repository (consumed)"
  value       = local.ecr_repository_url
}

output "github_oidc_role_arns" {
  description = "GitHub OIDC roles owned by the Landing Zone (consumed). Use them as AWS_CI_ROLE_ARN and AWS_DEPLOY_ROLE_ARN."
  value       = local.github_oidc_role_arns
}

output "pipeline_permission_targets" {
  description = "What the Landing Zone's GitHub roles must be allowed to touch for this environment (docs/landing-zone-integration.md)"
  value = {
    cluster_arn        = aws_ecs_cluster.this.arn
    service_arns       = ["arn:${local.partition}:ecs:${var.primary_region}:${local.account_id}:service/${aws_ecs_cluster.this.name}/${module.web.service_name}"]
    passable_role_arns = [module.web.execution_role_arn, module.web.task_role_arn]
    ecr_repository_arn = local.ecr_repository_arn
  }
}

output "key_strategy" {
  value = local.key_strategy
}

output "dashboard_name" {
  value = module.observability.dashboard_name
}

output "api_function_name" {
  description = "Function the web service invokes"
  value       = aws_lambda_function.api["api"].function_name
}

output "inventory_table_name" {
  value = aws_dynamodb_table.inventory.name
}

output "alert_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "alerts_dlq_url" {
  value = aws_sqs_queue.alerts_dlq.url
}

output "cognito_user_pool_id" {
  description = "Create users here (docs/runbook.md) unless cognito_allow_self_signup is true"
  value       = aws_cognito_user_pool.this.id
}

output "http_api_url" {
  description = "HTTP API endpoint when enable_http_api is true"
  value       = var.enable_http_api ? aws_apigatewayv2_api.this[0].api_endpoint : null
}
