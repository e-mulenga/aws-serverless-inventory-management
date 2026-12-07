# DR and resilience

| Component | Resilience | Recovery |
|---|---|---|
| Web service | Two Availability Zones in prod, autoscaling on CPU, deployment circuit breaker with rollback | Pipeline redeploys the last good image |
| Load balancer and Cognito | Regional, multi-AZ managed services | Re-apply Terraform |
| Functions | Managed, multi-AZ | Terraform apply rebuilds the package |
| Inventory table | Point-in-time recovery, deletion protection in prod, multi-AZ by design | Restore to a new table in the same Region from any second in the recovery window, then repoint through Terraform |
| Alerts | Retries, dead-letter queue, alarm | Replay messages from the queue after fixing the cause |

## Regional failover (Ireland)
Same code, second environment in eu-west-1 with its own Landing Zone state: apply Terraform with `primary_region` changed once the Landing Zone approves it, run the pipeline against that Region, then switch the Route 53 record. Table data moves with a DynamoDB export to S3 and an import into the new table. The Cognito user pool is regional, so users are re-created in the DR pool, and because the owner is the Cognito `sub`, the imported items must be re-keyed to the new subs. RPO is the age of the last export; RTO is the time to apply, import, deploy and switch DNS.

## Not covered
Cognito users and their `sub` values are not replicated across Regions. Global tables would replicate data but not sign-in; see the [roadmap](roadmap.md).
