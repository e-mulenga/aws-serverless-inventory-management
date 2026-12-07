# aws-serverless-inventory-management

A signed-in inventory app for small shops, built on serverless AWS. Shop owners add products, record restocks and sales, see stock levels and history, and get an e-mail once when an item runs low. A Streamlit web app runs on ECS Fargate in the AWS Enterprise Landing Zone behind an application load balancer that signs users in with Amazon Cognito. Lambda functions keep each shop's data in its own DynamoDB partition, update stock atomically and send alerts from the table stream. Terraform only.

![Executive view](architecture/diagrams/executive-architecture.png)

## What it builds

- ECS cluster and a Streamlit Fargate service in the Landing Zone's private subnets: no public IPs, no NAT, non-root, read-only root filesystem.
- Application load balancer with HTTPS (Landing Zone certificate), Route 53 alias, and Cognito sign-in before any page is served. Self sign-up is off by default.
- Inventory API function. Each request is scoped to the caller's own shop; stock changes are one transaction with an optimistic lock, so two sales at once cannot oversell and every stock level has one movement record behind it.
- DynamoDB table (one partition per shop) with a stream, point-in-time recovery, TTL on movements and encryption following the Landing Zone key strategy.
- Low-stock alerts: a stream-driven function publishes to an encrypted SNS topic once, when a sale takes a product to or below its threshold. Failed records go to a dead-letter queue that raises an alarm.
- Optional HTTP API with a Cognito JWT authorizer and throttling for programmatic clients, served by its own function.
- ECR, CloudWatch Logs, S3 and Lambda endpoints, only when the Landing Zone or VPC does not already have them.
- Autoscaling, alarms to the Landing Zone monitoring topic, and a CloudWatch dashboard.

## Whose inventory a request may touch

![Identity and request flow](architecture/diagrams/identity-and-request-flow.png)

The load balancer authenticates the user and adds a signed token. The web app forwards it and never trusts it. The function verifies the signature, the signer (this load balancer) and the expiry, and only then takes the owner. Every key includes the owner, so no request can reach another shop's items. The web task's only AWS permission is to invoke that one function, and the two entry paths use separate functions so neither can be used to forge the other.

## Alerts

![Low-stock alert flow](architecture/diagrams/low-stock-alert-flow.png)

## Landing Zone integration

![Landing Zone integration](architecture/diagrams/landing-zone-integration.png)

Reads the Landing Zone through remote state (contract_schema_version "3") and creates only the workload. It does not create a VPC, NAT, KMS key, ECR repository, OIDC provider, certificate or hosted zone. Missing Landing Zone exports fail the plan with a clear message. Details and the items for the Landing Zone owner are in [docs/landing-zone-integration.md](docs/landing-zone-integration.md).

## Regions

Primary af-south-1, DR eu-west-1. Every service used is available in af-south-1, so no Ireland provider alias is needed and no data leaves South Africa ([docs/regional-availability.md](docs/regional-availability.md)).

## Encryption

Dev/Test use AWS-managed keys, Prod uses CMK where governance requires, following the LZ key_strategy.

## Security

![Security architecture](architecture/diagrams/security-architecture.png)

Sign-in before any page, per-shop partitions, allow-list input rules, logs without product or user text, least-privilege roles, and CI scanning with tfsec, Checkov, gitleaks, Bandit, pip-audit and Trivy. Residual risks are listed in [docs/threat-model.md](docs/threat-model.md).

![Network architecture](architecture/diagrams/network-architecture.png)

## Pipeline

![CI/CD flow](architecture/diagrams/ci-cd-flow.png)

| Stage | What happens |
|---|---|
| Pull request | Backend and web unit tests, Bandit, image build, Trivy image scan. No AWS access. |
| Main | Same checks, then push `web-<sha>` to the shared ECR repository using the Landing Zone CI role. |
| dev, test, prod | `deploy.yml` assumes the Landing Zone deploy role for the environment, registers a new task definition and updates the web service. A failed rollout is restored to the previous task definition. |

The functions are packaged and deployed by Terraform, so a function change is `scripts/tf.sh <env> apply`.

## Resilience

![Disaster recovery](architecture/diagrams/disaster-recovery-diagram.png)

## Layout

```
provider.tf landing_zone.tf variables.tf data.tf main.tf auth.tf dynamodb.tf lambda.tf alerts.tf api.tf outputs.tf
modules/{alb,service,endpoints,observability}
backend/        inventory API and alert functions, shared code, unit tests
frontend/       Streamlit app, Dockerfile, unit tests
scripts/        tf.sh, build_lambda.sh, deploy_service.py, seed_demo.py, validate.sh, generate-diagrams.py
environments/   common.tfvars.example (shared) and dev, test, prod *.example files
.github/workflows/   ci, security, pipeline, deploy
tests/          posture and deploy-tool tests
```

## Deploy

```bash
# copy environments/common.tfvars.example and environments/dev/{backend.hcl,terraform.tfvars}.example to their names
# without .example, then fill in the Landing Zone values and the alert addresses
scripts/tf.sh dev init
scripts/tf.sh dev plan
scripts/tf.sh dev apply
```

Then follow [docs/runbook.md](docs/runbook.md) to confirm the alert subscriptions, set the GitHub variables, push the first image and create users. Run `scripts/validate.sh` before a pull request; CI runs `terraform validate` without credentials.

## Docs

[Business case](docs/BUSINESS-CASE.md) · [Decisions](docs/DECISIONS.md) · [Issues resolved](docs/ISSUES-RESOLVED.md) · [Landing Zone integration](docs/landing-zone-integration.md) · [Regional availability](docs/regional-availability.md) · [FinOps and KMS](docs/finops-and-kms.md) · [Threat model](docs/threat-model.md) · [DR and resilience](docs/dr-and-resilience.md) · [Data model](docs/data-model.md) · [API](docs/api.md) · [Testing](docs/testing-strategy.md) · [Roadmap](docs/roadmap.md) · [Runbook](docs/runbook.md)

Related: `aws-enterprise-landing-zone-terraform` (the Landing Zone), `aws-serverless-file-analytics`, `aws-microservices-cicd-platform`, `aws-ai-productivity-planner`.

## Licence

MIT, see [LICENSE](LICENSE).

---

## 👤 Author

**Emmanuel Mulenga** — Multi-Cloud Engineer
- 🌐 [![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=flat&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/emmanuel-mulenga)
- 💻 [![GitHub Profile](https://img.shields.io/badge/GitHub-e--mulenga-181717?style=flat&logo=github)](https://github.com/e-mulenga)

---
