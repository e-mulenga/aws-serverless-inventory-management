locals {
  web_port = "8501"
}

# ---------------------------------------------------------------- cluster and network access
resource "aws_ecs_cluster" "this" {
  name = local.name_prefix

  setting {
    name  = "containerInsights"
    value = var.container_insights ? "enabled" : "disabled"
  }

  depends_on = [terraform_data.landing_zone_contract]
}

resource "aws_security_group" "tasks" {
  name        = "${local.name_prefix}-tasks"
  description = "Fargate tasks: inbound from the load balancer only, outbound to AWS endpoints only"
  vpc_id      = local.vpc_id

  tags = { Name = "${local.name_prefix}-tasks" }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "tasks_from_alb" {
  for_each = toset([local.web_port])

  security_group_id            = aws_security_group.tasks.id
  referenced_security_group_id = module.alb.security_group_id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
  description                  = "Load balancer to container port ${each.value}"
}

resource "aws_vpc_security_group_egress_rule" "alb_to_tasks" {
  for_each = toset([local.web_port])

  security_group_id            = module.alb.security_group_id
  referenced_security_group_id = aws_security_group.tasks.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
  description                  = "Load balancer to tasks on port ${each.value}"
}

resource "aws_vpc_security_group_egress_rule" "tasks_to_endpoints" {
  security_group_id = aws_security_group.tasks.id
  cidr_ipv4         = local.vpc_cidr
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS to the VPC interface endpoints (ECR, CloudWatch Logs, Lambda)"
}

resource "aws_vpc_security_group_egress_rule" "tasks_to_s3" {
  security_group_id = aws_security_group.tasks.id
  prefix_list_id    = data.aws_prefix_list.s3.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS to S3 through the gateway endpoint (image layers)"
}

module "alb" {
  source = "./modules/alb"

  name_prefix         = local.name_prefix
  vpc_id              = local.vpc_id
  subnet_ids          = local.alb_subnet_ids
  enable_https        = true
  certificate_arn     = local.acm_certificate_arn
  deletion_protection = var.alb_deletion_protection
  hostname            = local.app_fqdn
  zone_id             = local.route53_zone_id

  depends_on = [terraform_data.landing_zone_contract]
}

module "endpoints" {
  source = "./modules/endpoints"
  count  = var.create_vpc_endpoints ? 1 : 0

  name_prefix             = local.name_prefix
  region                  = var.primary_region
  vpc_id                  = local.vpc_id
  vpc_cidr                = local.vpc_cidr
  subnet_ids              = local.task_subnet_ids
  private_route_table_ids = local.private_route_table_ids
  lz_endpoint_services    = local.lz_endpoint_services
  interface_services      = ["ecr.api", "ecr.dkr", "logs", "lambda"]

  depends_on = [terraform_data.landing_zone_contract]
}

# ---------------------------------------------------------------- web tier (Streamlit)
module "web" {
  source = "./modules/service"

  name_prefix        = local.name_prefix
  name               = "web"
  cluster_name       = aws_ecs_cluster.this.name
  cluster_arn        = aws_ecs_cluster.this.arn
  region             = var.primary_region
  vpc_id             = local.vpc_id
  subnet_ids         = local.task_subnet_ids
  security_group_ids = [aws_security_group.tasks.id]
  listener_arn       = module.alb.listener_arn
  alb_arn_suffix     = module.alb.arn_suffix

  image             = "${local.ecr_repository_url}:web-${var.initial_image_tag}"
  port              = tonumber(local.web_port)
  cpu               = var.web_cpu
  memory            = var.web_memory
  cpu_architecture  = var.task_cpu_architecture
  path_patterns     = ["/*"]
  priority          = 100
  health_check_path = "/_stcore/health"
  desired_count     = var.initial_desired_count
  min_count         = var.web_min_count
  max_count         = var.web_max_count

  environment_vars = {
    INVENTORY_FUNCTION_NAME = aws_lambda_function.api["api"].function_name
    AWS_REGION              = var.primary_region
    CURRENCY_CODE           = var.currency_code
  }
  writable_paths     = ["/tmp"]
  stickiness_seconds = 3600

  cognito = {
    user_pool_arn       = aws_cognito_user_pool.this.arn
    user_pool_client_id = aws_cognito_user_pool_client.alb.id
    user_pool_domain    = aws_cognito_user_pool_domain.this.domain
  }

  log_retention_days = var.log_retention_days
  log_kms_key_arn    = local.log_kms_arn
  alarm_actions      = var.enable_alarms && local.monitoring_topic_arn != null ? [local.monitoring_topic_arn] : []
  enable_alarms      = var.enable_alarms
  alarm_5xx          = var.alarm_5xx_threshold

  depends_on = [module.endpoints]
}

# The web task may invoke exactly one function. It has no DynamoDB, SNS or Cognito permissions.
data "aws_iam_policy_document" "web_task" {
  statement {
    sid       = "InvokeInventoryApi"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.api["api"].arn]
  }
}

resource "aws_iam_role_policy" "web_task" {
  name   = "invoke-inventory-api"
  role   = module.web.task_role_name
  policy = data.aws_iam_policy_document.web_task.json
}

module "observability" {
  source = "./modules/observability"

  name_prefix           = local.name_prefix
  region                = var.primary_region
  cluster_name          = aws_ecs_cluster.this.name
  alb_arn_suffix        = module.alb.arn_suffix
  services              = { web = { name = module.web.service_name, tg_arn_suffix = module.web.target_group_arn_suffix } }
  lambda_function_names = { for k, f in aws_lambda_function.api : k => f.function_name }
  alerts_function_name  = aws_lambda_function.alerts.function_name
  dlq_name              = aws_sqs_queue.alerts_dlq.name
  table_name            = aws_dynamodb_table.inventory.name
}

# authenticate-cognito: the load balancer itself calls the Cognito token and user info endpoints
# (public, TLS) and there is no NAT, so the load balancer security group needs outbound HTTPS.
resource "aws_vpc_security_group_egress_rule" "alb_to_cognito" {
  # checkov:skip=CKV_AWS_382: the load balancer must reach the Cognito endpoints; it sits in public subnets
  security_group_id = module.alb.security_group_id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "Load balancer to the Cognito endpoints for sign-in"
}
