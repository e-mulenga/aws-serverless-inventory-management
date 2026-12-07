#!/usr/bin/env bash
# Builds the function package into .build/lambda (zipped by Terraform's archive provider).
# The runtime is Python 3.13 on x86_64 by default; set LAMBDA_ARCH=arm64 together with lambda_architecture.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/.build/lambda"
ARCH="${LAMBDA_ARCH:-x86_64}"

case "$ARCH" in
  x86_64) PLATFORM="manylinux2014_x86_64" ;;
  arm64)  PLATFORM="manylinux2014_aarch64" ;;
  *) echo "LAMBDA_ARCH must be x86_64 or arm64" >&2; exit 2 ;;
esac

rm -rf "$OUT"
mkdir -p "$OUT"

# Dependencies (PyJWT, cryptography): wheels for the Lambda platform, never built from source
python3 -m pip install --quiet --no-cache-dir --requirement "$ROOT/backend/requirements.txt" \
  --target "$OUT" --platform "$PLATFORM" --python-version 3.13 --implementation cp --only-binary=:all:

# boto3 is provided by the Lambda runtime. Only the function code is copied.
cp "$ROOT"/backend/*.py "$OUT"/
echo "built $OUT ($ARCH)"
