# Testing strategy

| Layer | Where | What |
|---|---|---|
| Backend unit tests | `backend/tests` | Validation, repository (including isolation between shops, oversell protection, collision retry, deletion in batches, limits, TTL), routing and error codes, token checks (forged, expired, wrong signer, wrong algorithm, key-id injection), `AUTH_MODE` separation, alert crossing rules and per-record failure reporting |
| Frontend unit tests | `frontend/tests` | Function client, error wrapping, response shape checks |
| Posture tests | `tests/test_posture.py` | Provider pins, contract version, approved Regions, nothing Landing-Zone-owned recreated, sign-in and scoping, function modes, alert resilience, non-root image, docs and diagrams, encryption and author sections |
| Deploy tool tests | `tests/test_deploy_service.py` | Task definition rendering, rollout and rollback |
| Terraform | CI | `terraform fmt -check`, `terraform validate` without credentials |
| Security | CI | tfsec, Checkov, gitleaks, Bandit, pip-audit, Trivy (filesystem and image) |

Run all local checks with `scripts/validate.sh`. Backend tests use an in-memory DynamoDB stand-in that supports exactly the calls the repository makes, so no AWS access is needed. After a deploy, `scripts/seed_demo.py` loads demo products for one shop.
