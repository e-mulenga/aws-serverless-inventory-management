variable "az_count" {
  description = "Availability Zones used for tasks, load balancer and endpoints (1 for dev and test, 2 for prod)"
  type        = number
  default     = 2

  validation {
    condition     = var.az_count >= 1 && var.az_count <= 2
    error_message = "az_count must be 1 or 2 (the Landing Zone VPC has two zones)."
  }
}

# ---------------------------------------------------------------- web (Streamlit on Fargate)
variable "web_cpu" {
  description = "Fargate CPU units for the web task"
  type        = number
  default     = 512
}

variable "web_memory" {
  description = "Fargate memory (MiB) for the web task"
  type        = number
  default     = 1024
}

variable "web_min_count" {
  description = "Minimum web tasks"
  type        = number
  default     = 1
}

variable "web_max_count" {
  description = "Maximum web tasks"
  type        = number
  default     = 3
}

variable "initial_desired_count" {
  description = "Desired task count when the service is first created. 0 means the first pipeline deploy starts it (the pipeline owns image and count afterwards)."
  type        = number
  default     = 0
}

variable "initial_image_tag" {
  description = "Image tag used by the first task definition (web-<tag>). The pipeline registers real revisions."
  type        = string
  default     = "bootstrap"
}

variable "task_cpu_architecture" {
  description = "Fargate CPU architecture. X86_64 is the default because Graviton availability in af-south-1 is not assumed (docs/regional-availability.md)."
  type        = string
  default     = "X86_64"

  validation {
    condition     = contains(["X86_64", "ARM64"], var.task_cpu_architecture)
    error_message = "task_cpu_architecture must be X86_64 or ARM64."
  }
}

variable "app_hostname_prefix" {
  description = "Host name prefix under the Landing Zone domain (for example inventory-dev). Required: sign-in needs a stable HTTPS host name."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]{0,40}[a-z0-9])?$", var.app_hostname_prefix))
    error_message = "app_hostname_prefix must be a lower-case DNS label."
  }
}

variable "alb_deletion_protection" {
  description = "Protect the load balancer from deletion"
  type        = bool
  default     = false
}

variable "create_vpc_endpoints" {
  description = "Create the ECR, CloudWatch Logs, S3 and Lambda endpoints the tasks need (the Landing Zone has no NAT). Existing endpoints are detected and skipped."
  type        = bool
  default     = true
}

variable "container_insights" {
  description = "Enable ECS Container Insights (adds CloudWatch cost)"
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for task and function logs"
  type        = number
  default     = 30
}

variable "enable_alarms" {
  description = "Create alarms that notify the Landing Zone platform topic"
  type        = bool
  default     = true
}

variable "alarm_5xx_threshold" {
  description = "Target 5xx responses in five minutes that raise the alarm"
  type        = number
  default     = 10
}

# ---------------------------------------------------------------- inventory function
variable "lambda_memory_mb" {
  description = "Memory for the API function"
  type        = number
  default     = 256
}

variable "lambda_timeout_seconds" {
  description = "API function timeout. The web client waits 15 seconds."
  type        = number
  default     = 10
}

variable "lambda_reserved_concurrency" {
  description = "Reserved concurrency for the API function. null leaves it unreserved: a new account's low concurrency limit can reject a reservation."
  type        = number
  default     = null
}

variable "lambda_architecture" {
  description = "Function architecture. Must match scripts/build_lambda.sh (LAMBDA_ARCH, default x86_64)."
  type        = string
  default     = "x86_64"

  validation {
    condition     = contains(["x86_64", "arm64"], var.lambda_architecture)
    error_message = "lambda_architecture must be x86_64 or arm64."
  }
}

variable "max_products" {
  description = "Products one shop (signed-in user) may hold"
  type        = number
  default     = 500
}

variable "movement_retention_days" {
  description = "Days a stock movement is kept before DynamoDB TTL removes it. 0 keeps movements forever."
  type        = number
  default     = 730
}

variable "currency_code" {
  description = "Currency shown in the app and in alerts"
  type        = string
  default     = "KES"
}

variable "alb_key_url_template" {
  description = "Where the function fetches the ALB public key (region and kid are substituted). Empty uses the AWS documented endpoint."
  type        = string
  default     = ""
}

# ---------------------------------------------------------------- alerts
variable "alert_emails" {
  description = "Addresses that receive low-stock alerts. Each address must confirm the subscription e-mail AWS sends. Keep real addresses in terraform.tfvars (git-ignored)."
  type        = set(string)
  default     = []
}

variable "alert_dlq_retention_days" {
  description = "Days failed alert records stay in the dead-letter queue"
  type        = number
  default     = 14
}

# ---------------------------------------------------------------- data
variable "enable_pitr" {
  description = "Point-in-time recovery for the history table"
  type        = bool
  default     = true
}

variable "table_deletion_protection" {
  description = "Deletion protection for the history table"
  type        = bool
  default     = false
}

# ---------------------------------------------------------------- Cognito
variable "cognito_callback_extra_urls" {
  description = "Extra callback URLs (not normally needed: the ALB callback is derived)"
  type        = list(string)
  default     = []
}

variable "cognito_allow_self_signup" {
  description = "Let users register themselves. False means an administrator creates users."
  type        = bool
  default     = false
}

variable "cognito_deletion_protection" {
  description = "Deletion protection for the user pool"
  type        = bool
  default     = false
}

# ---------------------------------------------------------------- optional programmatic API
variable "enable_http_api" {
  description = "Create an HTTP API with a Cognito JWT authorizer for programmatic clients (its own function, so the web path and the API path cannot reach each other)"
  type        = bool
  default     = false
}

variable "api_throttle_rate" {
  description = "HTTP API steady-state requests per second"
  type        = number
  default     = 5
}

variable "api_throttle_burst" {
  description = "HTTP API burst"
  type        = number
  default     = 10
}
