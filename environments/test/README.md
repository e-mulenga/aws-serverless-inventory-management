# test environment

| | test |
|---|---|
| Encryption | AWS-managed keys |
| GitHub environment approval | optional reviewer |

Setup: copy `../common.tfvars.example` to `../common.tfvars`, and `backend.hcl.example` and `terraform.tfvars.example` here to their names without `.example` (all git-ignored). Fill in the Landing Zone values, then:

```bash
scripts/tf.sh test init
scripts/tf.sh test plan
scripts/tf.sh test apply
```

Then set `AWS_DEPLOY_ROLE_ARN` on the GitHub environment `test` to the Landing Zone deploy role (docs/runbook.md).
