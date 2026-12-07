output "security_group_id" {
  value = aws_security_group.alb.id
}

# Services attach rules to the HTTPS listener, or to the HTTP listener when HTTPS is off
output "listener_arn" {
  value = var.enable_https ? aws_lb_listener.https[0].arn : aws_lb_listener.http.arn
}

output "arn_suffix" {
  value = aws_lb.this.arn_suffix
}

output "dns_name" {
  value = aws_lb.this.dns_name
}

output "arn" {
  description = "Load balancer ARN. The function checks it as the signer of the sign-in token."
  value       = aws_lb.this.arn
}
