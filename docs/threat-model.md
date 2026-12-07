# Threat model

| Threat | Control |
|---|---|
| Anonymous access | ALB `authenticate-cognito` before any page; self sign-up off by default; optional MFA |
| One shop reads or changes another shop's stock | The owner comes from the verified token and is part of every key; tests cover read, write, delete and sale across owners |
| Forged or replayed identity | Function checks the ES256 signature, signer ARN (this ALB), expiry, and restricts the key id before fetching the key |
| A caller with invoke rights names an owner by faking API Gateway claims | `AUTH_MODE`: the web function refuses that event shape; only API Gateway may invoke the JWT function; an unset mode refuses everything |
| Compromised web task | Task role has only `lambda:InvokeFunction` on one function; no data permissions; read-only root filesystem; non-root |
| Overselling or negative stock | Transactional update with an optimistic lock |
| Injection through names or categories | Allow-list pattern, length limits, numeric bounds, request size limit; values never reach expressions as text |
| Alert flooding | Alert only on a threshold crossing; per-record retries; dead-letter queue and alarm |
| Data leakage in logs | Logs hold event names, ids and counts only. Never product or user text |
| Over-broad IAM | Named ARNs only; separate roles for the API and alert functions |
| Cost abuse | Product limit per shop, request size limit, optional API throttling and reserved concurrency |
| Supply chain | Pinned dependencies, pip-audit, Bandit, Trivy, Checkov, tfsec, gitleaks |
| Stolen CI credentials | No stored AWS keys; Landing Zone OIDC roles |

## Residual risks
1. **Token verification sits in the function, not the web app.** A compromised web task could replay a captured token until it expires (default 60 minutes). Mitigation: short token validity and a single function permission.
2. **The key endpoint depends on internet reachability from the function.** Keys are cached per container; if the endpoint is unreachable the request is refused.
3. **Alerts go to one address list per environment.** All shops in an environment share the alert topic. Per-shop alerts are on the roadmap.
4. **Alert messages carry product names** to the subscribed addresses by e-mail, which is not encrypted end to end.
5. **Cognito Essentials tier** has no adaptive authentication or compromised-credential checks.
6. **Open check items** for the Landing Zone owner are in [landing-zone-integration.md](landing-zone-integration.md).
