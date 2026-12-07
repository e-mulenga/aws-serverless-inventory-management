# Decisions

## ADR-001 Streamlit on Fargate behind an ALB with Cognito sign-in
The original Streamlit app called the API, or DynamoDB directly, from wherever it was hosted. The web tier now runs on ECS Fargate in the Landing Zone's private subnets. The ALB `authenticate-cognito` action signs users in before any page is served, so anonymous users never reach Streamlit. Sign-in needs HTTPS and a stable host name, so the plan fails without the Landing Zone certificate and domain.

## ADR-002 One partition per shop, identity verified in the function
Every item is stored under `PK = OWNER#<cognito sub>`. The function takes the owner from a verified token, never from a request field, so a caller cannot name another shop. The ALB adds a signed token (`x-amzn-oidc-data`, ES256); the function checks the signature, the signer (this ALB's ARN), the expiry and a sanitised key id before it trusts the owner.

## ADR-003 Two functions, one per entry path (AUTH_MODE)
The same code runs as `api` (`AUTH_MODE=alb`, invoked by the web task) and, only when the HTTP API is enabled, `api_jwt` (`AUTH_MODE=jwt`, invoked only by API Gateway). Each function refuses the other path's event shape. Without this, a caller allowed to invoke the web function could forge API Gateway authorizer claims and name any owner. The web task role may invoke only `api`; API Gateway may invoke only `api_jwt`. An unset mode refuses every request.

## ADR-004 Web reaches the function by direct invoke over PrivateLink
The Landing Zone VPC has no NAT. The task role holds `lambda:InvokeFunction` on one function and reaches it through a Lambda interface endpoint (created only if absent). The web tier has no internet path and no data permissions.

## ADR-005 Functions stay outside the VPC
They talk to DynamoDB and SNS by IAM over AWS public endpoints. The ALB key endpoint used for token verification is also public, and there is no NAT. Access is controlled by IAM, not by network position.

## ADR-006 Atomic stock changes with an optimistic lock
The original read a product, changed it in memory and wrote it back, so two sales at once could both succeed. Now a movement is applied with one transaction: update the product only if its stock is still the value the new stock was computed from, and write the movement record in the same transaction. A collision retries (up to four attempts) and then returns 409. Stock can never go negative, and every stock level has exactly one movement behind it. Opening stock is written the same way.

## ADR-007 Alerts from the DynamoDB stream, not from the sale request
The original published to SNS inside the sale request and on every sale below the threshold. Now the table stream feeds an alerts function that publishes once, when a sale takes a product from above its threshold to at or below it. Threshold edits, restocks and repeat sales do not alert. The event source mapping filters to product records, reports per-record failures, retries three times and then writes to a dead-letter queue that raises an alarm. A failed alert never fails or delays a sale.

## ADR-008 SNS e-mail subscriptions, not SES
SES needs a verified sender and domain and was configured with a placeholder sender in the original. An encrypted SNS topic with e-mail subscriptions needs only the addresses (each confirms once). Addresses live in the git-ignored `terraform.tfvars`.

## ADR-009 No generative AI in the first release
The product name says assistant, but the original contains no model calls. Adding one would send shop data to a Region outside South Africa (Nova is not offered in af-south-1), so it is on the [roadmap](roadmap.md) as an explicit later choice. All services used are available in af-south-1, so no Ireland provider alias is needed.

## ADR-010 Keys follow the Landing Zone key_strategy
With aws-managed keys the table, queue, topic and log groups use AWS-managed encryption. With CMKs they use the Landing Zone `shared_kms_keys` slot named by `data_kms_domain` and `log_kms_domain` (default `analytics`). `require_cmk` fails a prod plan if the Landing Zone has none. No key is created here.

## ADR-011 The pipeline owns the web task definition and count
Terraform creates the first task definition and service, then ignores `task_definition` and `desired_count`. The functions are packaged and deployed by Terraform (`scripts/tf.sh` runs `scripts/build_lambda.sh` first), so a function change is a Terraform apply and a web change is a pipeline run.

## ADR-012 Plain-Python backend
The function package has two dependencies (PyJWT and cryptography, for token verification). Validation uses a short allow-list pattern and explicit numeric rules instead of Pydantic, so the package stays small and the cold start short.

## ADR-013 No load balancer access logs
Access logs need an S3 bucket in the load balancer's Region and the Landing Zone log buckets are in us-east-1. Recorded as a Checkov skip. Revisit if the Landing Zone adds an af-south-1 log bucket.
