#!/usr/bin/env bash
# Runs Terraform for one environment.
# Usage: scripts/tf.sh <dev|test|prod> <init|plan|apply|destroy|output|...> [args]
# Variables: environments/common.tfvars (shared) then environments/<env>/terraform.tfvars.
# State lives in the Landing Zone state bucket named in environments/<env>/backend.hcl (git-ignored).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV="${1:?env: dev|test|prod}"
CMD="${2:?command}"
shift 2

case "$ENV" in dev|test|prod) ;; *) echo "unknown environment: $ENV" >&2; exit 2 ;; esac

TF="${TF_BIN:-terraform}"
ENVDIR="$ROOT/environments/$ENV"
[ -f "$ENVDIR/backend.hcl" ] || { echo "missing $ENVDIR/backend.hcl (copy backend.hcl.example)" >&2; exit 2; }
[ -f "$ROOT/environments/common.tfvars" ] || { echo "missing environments/common.tfvars (copy common.tfvars.example)" >&2; exit 2; }
[ -f "$ENVDIR/terraform.tfvars" ] || { echo "missing $ENVDIR/terraform.tfvars (copy terraform.tfvars.example)" >&2; exit 2; }

# Shared values first, then the environment's own file (later files win)
VARS=(-var-file="$ROOT/environments/common.tfvars" -var-file="$ENVDIR/terraform.tfvars")

case "$CMD" in
  init)
    exec "$TF" -chdir="$ROOT" init -reconfigure -backend-config="$ENVDIR/backend.hcl" \
      -backend-config="key=aws-serverless-inventory-management/$ENV.tfstate" "$@" ;;
  plan|apply|destroy|import|refresh)
    # The function package must exist before Terraform reads it
    bash "$ROOT/scripts/build_lambda.sh"
    exec "$TF" -chdir="$ROOT" "$CMD" "${VARS[@]}" "$@" ;;
  *)
    exec "$TF" -chdir="$ROOT" "$CMD" "$@" ;;
esac
