# The Landing Zone VPC has no NAT gateway, so Fargate reaches ECR, CloudWatch Logs and S3 privately.
# Each endpoint is created only when neither the Landing Zone nor the VPC already has it.

locals {
  interface_services = var.interface_services
  s3_service         = "com.amazonaws.${var.region}.s3"
}

locals {

  create_interface = {
    for s in local.interface_services :
    s => "com.amazonaws.${var.region}.${s}"

    if !contains(
      var.lz_endpoint_services,
      "com.amazonaws.${var.region}.${s}"
    )
  }

  create_s3 = !contains(var.lz_endpoint_services, local.s3_service)
}

resource "aws_security_group" "endpoints" {
  count = length(local.create_interface) > 0 ? 1 : 0

  name        = "${var.name_prefix}-endpoints"
  description = "Interface endpoints: HTTPS from inside the VPC"
  vpc_id      = var.vpc_id

  tags = { Name = "${var.name_prefix}-endpoints" }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_https" {
  count = length(local.create_interface) > 0 ? 1 : 0

  security_group_id = aws_security_group.endpoints[0].id
  cidr_ipv4         = var.vpc_cidr
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS from the VPC"
}

resource "aws_vpc_endpoint" "interface" {
  for_each = local.create_interface

  vpc_id              = var.vpc_id
  service_name        = each.value
  vpc_endpoint_type   = "Interface"
  subnet_ids          = var.subnet_ids
  security_group_ids  = [aws_security_group.endpoints[0].id]
  private_dns_enabled = true

  tags = { Name = "${var.name_prefix}-${replace(each.key, ".", "-")}" }
}

resource "aws_vpc_endpoint" "s3" {
  count = local.create_s3 ? 1 : 0

  vpc_id            = var.vpc_id
  service_name      = local.s3_service
  vpc_endpoint_type = "Gateway"
  route_table_ids   = tolist(var.private_route_table_ids)

  tags = { Name = "${var.name_prefix}-s3" }
}
