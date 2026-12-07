output "created_interface_endpoints" {
  value = sort(keys(aws_vpc_endpoint.interface))
}

output "created_s3_gateway" {
  value = local.create_s3
}
