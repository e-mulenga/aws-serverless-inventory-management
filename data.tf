data "aws_subnet" "private" {
  for_each = toset(local.private_subnet_ids)
  id       = each.value
}

data "aws_subnet" "public" {
  for_each = toset(local.public_subnet_ids)
  id       = each.value
}

# Route tables are not exported by the Landing Zone: resolve them from the subnets.
data "aws_route_table" "private" {
  for_each  = toset(local.private_subnet_ids)
  subnet_id = each.value
}

data "aws_prefix_list" "s3" {
  name = "com.amazonaws.${var.primary_region}.s3"
}

locals {
  # One subnet per AZ, first az_count zones in order
  private_by_az = { for s in data.aws_subnet.private : s.availability_zone => s.id... }
  public_by_az  = { for s in data.aws_subnet.public : s.availability_zone => s.id... }
  azs           = slice(sort(keys(local.private_by_az)), 0, var.az_count)

  task_subnet_ids = [for az in local.azs : local.private_by_az[az][0]]
  alb_subnet_ids  = [for az in local.azs : local.public_by_az[az][0]]

  app_fqdn = var.app_hostname_prefix != "" && local.route53_domain_name != null ? "${var.app_hostname_prefix}.${local.route53_domain_name}" : null
}
