# Regional availability

Checked 2026-12-05 against AWS documentation. Re-check before each deployment: availability changes.

| Service | af-south-1 | Where it runs here |
|---|---|---|
| ECS and Fargate, ALB, ECR, CloudWatch, X-Ray | Available | af-south-1 |
| Cognito user pools (ALB authenticate action) | Available | af-south-1 |
| Lambda (including DynamoDB stream event source mappings with filters) | Available | af-south-1 |
| DynamoDB (streams, point-in-time recovery, TTL) | Available | af-south-1 |
| SNS, SQS | Available | af-south-1 |
| API Gateway HTTP API (optional) | Available | af-south-1 |

Every service used is available in af-south-1, so no Ireland provider alias is needed and no data leaves South Africa. eu-west-1 is the DR Region only ([dr-and-resilience.md](dr-and-resilience.md)). Landing Zone log buckets are in us-east-1.

## To check on first deploy
- Fargate Graviton (ARM64) and Lambda arm64 in af-south-1. Defaults are x86_64.
- The ALB public-key endpoint for af-south-1. `alb_key_url_template` overrides the default.
