variable "name_prefix" {
  type = string
}

variable "region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "vpc_cidr" {
  type = string
}

variable "subnet_ids" {
  description = "Private subnets for the interface endpoints"
  type        = list(string)
}

variable "private_route_table_ids" {
  description = "Route tables the S3 gateway endpoint attaches to"
  type        = set(string)
}

variable "lz_endpoint_services" {
  description = "Endpoint service names the Landing Zone already provides (for example com.amazonaws.af-south-1.logs)"
  type        = set(string)
  default     = []
}

variable "interface_services" {
  description = "Interface endpoint service suffixes to ensure (for example ecr.api, logs, lambda)"
  type        = set(string)
  default     = ["ecr.api", "ecr.dkr", "logs"]
}
