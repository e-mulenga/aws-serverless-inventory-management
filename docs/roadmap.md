# Roadmap

- Per-shop alerts: put the owner in the SNS message attributes and subscribe with filter policies, or send through SES from a verified domain.
- Reorder suggestions from sales history with a Bedrock model, as an explicit opt-in (data would leave South Africa; the Ireland rule and the Landing Zone guardrail would apply).
- Barcode scanning and CSV import for opening stock.
- Suppliers and purchase orders (the original data-model notes mention suppliers).
- Federated sign-in (Entra) for the user pool.
- AWS WAF on the load balancer once the Landing Zone provides a web ACL.
- Load balancer access logs once the Landing Zone has an af-south-1 log bucket.
- DynamoDB global tables for a warm Ireland standby, if sign-in is also made multi-Region.
