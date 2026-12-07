# Landing Zone integration

This repository reads the Landing Zone through `terraform_remote_state` (contract_schema_version "2") and creates only the workload.

| Consumed (never recreated) | Used for |
|---|---|
| `af_south_1.vpc_id`, `vpc_cidr_block`, `private_subnet_ids`, `public_subnet_ids` | Tasks in private subnets, load balancer in public subnets |
| `ecr_repository_urls["shared-applications"]` | The web image (`web-<sha>`) |
| `github_oidc_provider_arn`, `github_oidc_role_arns` | CI and deploy identities. Owned by the Landing Zone. |
| `acm_certificate_arn`, `route53_zone_id`, `route53_domain_name` | HTTPS listener and the application host name (required for sign-in) |
| `monitoring_topic_arn` | Alarm notifications |
| `key_strategy`, `shared_kms_keys` | Table, stream, queue, topic, function environment and log encryption in CMK mode (`data_kms_domain`, `log_kms_domain`) |
| `vpc_interface_endpoints` | Skip endpoints the Landing Zone already provides |

Plan-time guards in `landing_zone.tf` fail with a clear message when the contract version differs, a Region is not approved, the shared ECR key is missing, the certificate or domain is missing, `require_cmk` is true but the strategy is aws-managed, a CMK slot is empty, or there are fewer subnets than `az_count`.

## Created here
ECS cluster, web service with execution and task roles, ALB and listener rule with Cognito sign-in, Cognito user pool, client and domain, API function (and the API-Gateway function when enabled), alerts function and its stream mapping, DynamoDB table, SNS topic and subscriptions, dead-letter queue, optional HTTP API, task security group, alarms, dashboard, and (only when absent) ECR, Logs, S3 and Lambda endpoints.

## Not created here
VPC, NAT, KMS keys, Bedrock guardrails, ECR repositories, the OIDC provider and roles, certificates, hosted zones, Security Hub, GuardDuty, CloudTrail, Config, Identity Center. The test suite fails if any of these appear as a resource.

## Items for the Landing Zone owner
1. **GitHub roles.** `github_oidc_role_arns` exports one role (`platform`). Add a CI role (trust `refs/heads/main`, ECR push to shared-applications) and a deploy role per environment (trust the GitHub environment). The `pipeline_permission_targets` output lists the ARNs to scope them to.
2. **CMK slots.** `shared_kms_keys` is null for every slot today. Prod with `require_cmk = true` plans only after the Landing Zone exports a key for `analytics` (or the slots named in `data_kms_domain` and `log_kms_domain`), with a policy for DynamoDB, Lambda, SQS, SNS and CloudWatch Logs.
3. **Endpoints export.** No `vpc_interface_endpoints` are exported today, so the endpoints module checks the VPC itself.
4. **Certificate coverage.** The ACM certificate must cover `<app_hostname_prefix>.<route53_domain_name>`.
5. **Region SCP.** Confirm `scp_region_restriction_policy_id` allows af-south-1 (and eu-west-1 for DR) for Cognito, Lambda, DynamoDB, SNS, SQS and X-Ray.
6. **Monitoring topic.** Alarms notify `monitoring_topic_arn`. Subscribe the operations addresses to it.
