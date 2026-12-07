# prod environment

| | prod |
|---|---|
| Encryption | Customer-managed keys where the Landing Zone provides them (require_cmk = true) |
| GitHub environment approval | required reviewers |

Setup: copy `../common.tfvars.example` to `../common.tfvars`, and `backend.hcl.example` and `terraform.tfvars.example` here to their names without `.example` (all git-ignored). Fill in the Landing Zone values, then:

```bash
scripts/tf.sh prod init
scripts/tf.sh prod plan
scripts/tf.sh prod apply
```

Then set `AWS_DEPLOY_ROLE_ARN` on the GitHub environment `prod` to the Landing Zone deploy role (docs/runbook.md).
