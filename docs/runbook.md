# Runbook

## 1. Prepare
1. Copy `environments/common.tfvars.example` to `environments/common.tfvars`, and `backend.hcl.example` and `terraform.tfvars.example` in `environments/<env>` to their names without `.example` (all git-ignored). Fill in the Landing Zone values and `alert_emails`.
2. Check [landing-zone-integration.md](landing-zone-integration.md): the Landing Zone must export the certificate and domain.

## 2. Deploy the infrastructure
```bash
scripts/tf.sh dev init
scripts/tf.sh dev plan
scripts/tf.sh dev apply
```
`scripts/tf.sh` builds the function package first (`scripts/build_lambda.sh`, Python 3.13, pip needed). Each alert address receives a subscription e-mail from AWS and must confirm it.

## 3. GitHub
Create environments `dev`, `test`, `prod` (add approvals on `test` and `prod`). Repository variables: `AWS_CI_ROLE_ARN`, `ECR_REPOSITORY_URL`. Environment variable: `AWS_DEPLOY_ROLE_ARN` (Landing Zone deploy role). The `github_oidc_role_arns` and `ecr_repository_url` outputs give the values. `deploy.yml` assumes the default `project_name` (`inventory`); change the cluster and service names there if you change it.

## 4. First image
Push to `main`. The pipeline tests, scans, builds `web-<sha>`, pushes it, and deploys dev then test then prod. The first deploy starts the service (`initial_desired_count = 0`).

## 5. Create users
Self sign-up is off. Use the `cognito_user_pool_id` output:
```bash
aws cognito-idp admin-create-user --region af-south-1 --user-pool-id <pool-id> --username <email> \
  --user-attributes Name=email,Value=<email> Name=email_verified,Value=true
```
Open the `app_url` output and sign in.

## 6. Demo data (optional)
Find the user's `sub` (`aws cognito-idp admin-get-user ...`), then:
```bash
python3 scripts/seed_demo.py --table <inventory_table_name output> --owner <sub>
```

## 7. Test an alert
Sell enough of a product to take it to its threshold. One e-mail arrives. A second sale of the same product does not send another.

## 8. Change the functions
Edit `backend/`, then `scripts/tf.sh <env> apply`. The web image is not involved.

## Troubleshooting
| Symptom | Check |
|---|---|
| Plan fails on a precondition | The message names the missing Landing Zone export |
| Sign-in redirects fail | The certificate covers the host name; the callback URL is `https://<host>/oauth2/idpresponse` |
| 401 from the function | `ALB_ARN` matches this ALB; the key endpoint is reachable (`alb_key_url_template`) |
| 400 "Unsupported request" | A client is using the wrong function for its entry path (`AUTH_MODE`) |
| No alert e-mail | The subscription is confirmed; the dead-letter queue is empty; function logs show `alerts_processed` |
| Web tasks do not start | ECR, Logs and Lambda endpoints exist; image tag `web-<sha>` is in the shared repository |
