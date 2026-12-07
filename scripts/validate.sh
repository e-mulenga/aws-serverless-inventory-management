#!/usr/bin/env bash
# Local gate: the same checks CI runs, without AWS access.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

terraform fmt -check -recursive
terraform init -backend=false -input=false >/dev/null
mkdir -p .build/lambda # validate does not need the packaged function
terraform validate

python3 -I -m unittest discover -s tests -v
(cd backend && python3 -I -m unittest discover -s tests)
(cd frontend && python3 -I -m unittest discover -s tests)
for f in scripts/*.sh; do bash -n "$f"; done
echo "validate: ok"
