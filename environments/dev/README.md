# dev environment

| | dev |
|---|---|
| Encryption | AWS-managed keys |
| GitHub environment approval | none |

Setup: copy `../common.tfvars.example` to `../common.tfvars`, and `backend.hcl.example` and `terraform.tfvars.example` here to their names without `.example` (all git-ignored). Fill in the Landing Zone values, then:

```bash
scripts/tf.sh dev init
scripts/tf.sh dev plan
scripts/tf.sh dev apply
```

Then set `AWS_DEPLOY_ROLE_ARN` on the GitHub environment `dev` to the Landing Zone deploy role (docs/runbook.md).
