# Security policy

Report vulnerabilities privately through GitHub security advisories on this repository. Do not open a public issue for a vulnerability. Never commit state files, `backend.hcl`, `terraform.tfvars` or tokens. CI runs gitleaks, tfsec, Checkov, Trivy and Bandit on every pull request, and the pipeline authenticates to AWS with short-lived OIDC tokens only: there are no stored AWS keys.
