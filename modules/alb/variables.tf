variable "name_prefix" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  description = "Public subnets, one per Availability Zone"
  type        = list(string)
}

variable "enable_https" {
  type = bool
}

variable "certificate_arn" {
  description = "Landing Zone ACM certificate in the load balancer's Region"
  type        = string
  default     = null
}

variable "deletion_protection" {
  type = bool
}

variable "hostname" {
  description = "Application host name for the Route 53 alias; null skips the record"
  type        = string
  default     = null
}

variable "zone_id" {
  description = "Landing Zone hosted zone"
  type        = string
  default     = null
}
