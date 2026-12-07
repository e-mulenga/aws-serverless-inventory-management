# Design issues resolved

Issues found in the original Smart Inventory Assistant and in fitting it to the Landing Zone.

| Issue | Resolution |
|---|---|
| HTTP API with no authentication and CORS `*` | Users sign in at the load balancer. The web tier calls the function privately. The optional API uses a Cognito JWT authorizer, no CORS and throttling. |
| One table shared by everyone | One partition per shop; the owner comes from a verified token. |
| Stock changed by read, modify, write, so two sales could both pass | Transaction with an optimistic lock, retried on collision (ADR-006). |
| Stock and movement written separately | One transaction writes both. |
| Alerts sent inside the sale request and on every sale below the threshold | Stream-driven alert once per threshold crossing, with retries, dead-letter queue and alarm (ADR-007). |
| SES sender and recipient hard-coded, one a personal address | SNS topic; addresses come from `alert_emails` in the git-ignored tfvars; examples use `example.com`. |
| A live API URL and a us-east-1 default baked into code and docs | Everything comes from Terraform outputs and environment variables. No account IDs in the repository. |
| Three storage back ends (JSON file, DynamoDB, API) selected by an environment variable, and the UI could talk to DynamoDB directly | One path: UI, then function, then table. |
| A second FastAPI back end duplicating the Lambda handlers | Removed. The function is the only back end. |
| Handlers imported the front end through a `sys.path` hack | Clean package: `backend/` and `frontend/` are separate and tested separately. |
| Full table scan filtered in code | Query on the shop's partition with `begins_with`. |
| Product deletion left its movements behind | Movements are deleted with the product, in batches. |
| Movements kept forever | Optional TTL (`movement_retention_days`, default 730). |
| A Terraform state backup, a saved API response and a separate bootstrap state-bucket module committed | Removed. State lives in the Landing Zone state bucket. |
| Provider `~> 5.0`, us-east-1, own state and own SNS topic | Provider `>= 6.27.0, < 7.0`, af-south-1, Landing Zone remote state (contract "2") with plan-time preconditions. |
| Two Lambda handlers with a duplicated routing and CORS header block | One router with an explicit route table; unknown routes return 404. |
| Input checks blocked a few strings only | Allow-list for names and categories, numeric bounds, request size limit, product limit per shop. |
| The Fargate task has no NAT to reach ECR, Logs or Lambda | Endpoints, created only when missing. |
| The ALB must call Cognito and there is no NAT for it | The ALB security group allows outbound HTTPS (a documented requirement of the authenticate action). |
| Screenshots of the original deployment | Not carried over. The README uses architecture diagrams. |
