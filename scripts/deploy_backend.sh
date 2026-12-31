#!/usr/bin/env bash
set -euo pipefail

# Package and update the backend AWS Lambda function.
# Usage:
#   ./scripts/deploy_backend.sh [--dry-run]
#
# Optional environment overrides:
#   ENVIRONMENT              Target environment suffix (default: prod)
#   BACKEND_RESOURCE_PREFIX  Lambda naming prefix (default: twin)
#   DEFAULT_AWS_REGION       AWS region for Lambda (default: ap-south-1)
#   LAMBDA_FUNCTION_NAME     Explicit Lambda function name (default: <prefix>-<env>-api)

DRY_RUN=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      sed -n '4,12p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--dry-run]" >&2
      exit 1
      ;;
  esac
done

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Preserve caller overrides before loading root .env
OVERRIDE_ENV="${ENVIRONMENT:-}"
OVERRIDE_PREFIX="${BACKEND_RESOURCE_PREFIX:-}"
OVERRIDE_REGION="${DEFAULT_AWS_REGION:-}"
OVERRIDE_FN="${LAMBDA_FUNCTION_NAME:-}"

if [[ -f .env ]]; then
  # shellcheck disable=SC1091
  set -a
  source .env
  set +a
fi

ENVIRONMENT="${OVERRIDE_ENV:-${ENVIRONMENT:-prod}}"
RESOURCE_PREFIX="${OVERRIDE_PREFIX:-${BACKEND_RESOURCE_PREFIX:-twin}}"
AWS_REGION="${OVERRIDE_REGION:-${DEFAULT_AWS_REGION:-ap-south-1}}"
LAMBDA_FUNCTION_NAME="${OVERRIDE_FN:-${LAMBDA_FUNCTION_NAME:-${RESOURCE_PREFIX}-${ENVIRONMENT}-api}}"

for cmd in aws uv docker; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: required command '$cmd' is not installed." >&2
    exit 1
  fi
done

if ! docker info >/dev/null 2>&1; then
  echo "Error: Docker daemon is not running or not accessible." >&2
  exit 1
fi

echo "Checking Lambda function: ${LAMBDA_FUNCTION_NAME} (${AWS_REGION})..."
aws lambda get-function-configuration \
  --function-name "$LAMBDA_FUNCTION_NAME" \
  --region "$AWS_REGION" \
  --query 'FunctionName' \
  --output text >/dev/null

echo "Running backend syntax check..."
(
  cd "$ROOT_DIR/backend"
  PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/ai-twin-pycache" \
    uv run python -m compileall -q main lambda_handler.py deploy.py
)

echo "Target AWS Region    : ${AWS_REGION}"
echo "Target Lambda        : ${LAMBDA_FUNCTION_NAME}"

if [[ "$DRY_RUN" == "true" ]]; then
  echo "Dry run complete: Docker, backend syntax, and Lambda target verified."
  exit 0
fi

echo "Packaging and deploying Lambda function ${LAMBDA_FUNCTION_NAME}..."
(
  cd "$ROOT_DIR/backend"
  DEFAULT_AWS_REGION="$AWS_REGION" \
  LAMBDA_FUNCTION_NAME="$LAMBDA_FUNCTION_NAME" \
    uv run deploy.py
)

echo "Backend deployment complete!"
