#!/usr/bin/env bash
set -euo pipefail

# Build the Next.js static export, sync to S3, and invalidate CloudFront cache.
# Usage:
#   ./scripts/deploy_frontend.sh [--dry-run] [--wait] [--skip-build]
#
# Optional environment overrides:
#   ENVIRONMENT                 Target environment suffix (default: prod)
#   FRONTEND_RESOURCE_PREFIX    Bucket naming prefix (default: twin)
#   DEFAULT_AWS_REGION          AWS region for S3 bucket (default: ap-south-1)
#   FRONTEND_BUCKET             Explicit S3 bucket name
#   CLOUDFRONT_DISTRIBUTION_ID  Explicit CloudFront distribution ID
#   INVALIDATION_PATHS          CloudFront invalidation paths (default: /*)

DRY_RUN=false
WAIT_FOR_INVALIDATION=false
SKIP_BUILD=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --wait)
      WAIT_FOR_INVALIDATION=true
      shift
      ;;
    --skip-build)
      SKIP_BUILD=true
      shift
      ;;
    -h|--help)
      sed -n '4,15p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--dry-run] [--wait] [--skip-build]" >&2
      exit 1
      ;;
  esac
done

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Preserve caller overrides before loading root .env
OVERRIDE_ENV="${ENVIRONMENT:-}"
OVERRIDE_PREFIX="${FRONTEND_RESOURCE_PREFIX:-}"
OVERRIDE_REGION="${DEFAULT_AWS_REGION:-}"
OVERRIDE_ACCOUNT_ID="${AWS_ACCOUNT_ID:-}"
OVERRIDE_BUCKET="${FRONTEND_BUCKET:-}"
OVERRIDE_DIST_ID="${CLOUDFRONT_DISTRIBUTION_ID:-}"
OVERRIDE_PATHS="${INVALIDATION_PATHS:-}"

if [[ -f .env ]]; then
  # shellcheck disable=SC1091
  set -a
  source .env
  set +a
fi

ENVIRONMENT="${OVERRIDE_ENV:-${ENVIRONMENT:-prod}}"
RESOURCE_PREFIX="${OVERRIDE_PREFIX:-${FRONTEND_RESOURCE_PREFIX:-twin}}"
AWS_REGION="${OVERRIDE_REGION:-${DEFAULT_AWS_REGION:-ap-south-1}}"
AWS_ACCOUNT_ID="${OVERRIDE_ACCOUNT_ID:-${AWS_ACCOUNT_ID:-}}"
FRONTEND_BUCKET="${OVERRIDE_BUCKET:-${FRONTEND_BUCKET:-}}"
CLOUDFRONT_DISTRIBUTION_ID="${OVERRIDE_DIST_ID:-${CLOUDFRONT_DISTRIBUTION_ID:-}}"
INVALIDATION_PATHS="${OVERRIDE_PATHS:-${INVALIDATION_PATHS:-/*}}"

for cmd in aws npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: required command '$cmd' is not installed." >&2
    exit 1
  fi
done

if [[ ! -f "$ROOT_DIR/frontend/.env.production" ]]; then
  echo "Error: frontend/.env.production is missing. Create it with production NEXT_PUBLIC_* values before deploying." >&2
  exit 1
fi

if [[ -z "$AWS_ACCOUNT_ID" ]]; then
  AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
fi

if [[ -z "$FRONTEND_BUCKET" ]]; then
  FRONTEND_BUCKET="${RESOURCE_PREFIX}-${ENVIRONMENT}-frontend-${AWS_ACCOUNT_ID}"
fi

echo "Checking S3 frontend bucket: ${FRONTEND_BUCKET}..."
aws s3api head-bucket --bucket "$FRONTEND_BUCKET" --region "$AWS_REGION" >/dev/null

if [[ -z "$CLOUDFRONT_DISTRIBUTION_ID" ]]; then
  echo "Resolving CloudFront distribution for origin ${FRONTEND_BUCKET}.s3*..."
  CLOUDFRONT_DISTRIBUTION_ID="$(aws cloudfront list-distributions \
    --query "DistributionList.Items[?Origins.Items[?starts_with(DomainName, '${FRONTEND_BUCKET}.s3')]].Id | [0]" \
    --output text)"
fi

if [[ -z "$CLOUDFRONT_DISTRIBUTION_ID" || "$CLOUDFRONT_DISTRIBUTION_ID" == "None" ]]; then
  echo "Error: could not find a CloudFront distribution for bucket '${FRONTEND_BUCKET}'." >&2
  echo "Set CLOUDFRONT_DISTRIBUTION_ID explicitly and retry." >&2
  exit 1
fi

echo "Target AWS Region    : ${AWS_REGION}"
echo "Target S3 Bucket     : ${FRONTEND_BUCKET}"
echo "Target Distribution  : ${CLOUDFRONT_DISTRIBUTION_ID}"
echo "Invalidation Paths   : ${INVALIDATION_PATHS}"

if [[ "$DRY_RUN" == "true" ]]; then
  echo "Dry run complete: frontend/.env.production, S3 bucket, and CloudFront distribution verified."
  exit 0
fi

if [[ "$SKIP_BUILD" != "true" ]]; then
  echo "Building frontend static export..."
  cd "$ROOT_DIR/frontend"
  if [[ ! -d node_modules ]]; then
    npm ci
  fi
  npm run build
  cd "$ROOT_DIR"
fi

if [[ ! -f "$ROOT_DIR/frontend/out/index.html" ]]; then
  echo "Error: frontend/out/index.html not found after build." >&2
  exit 1
fi

echo "Syncing frontend/out to s3://${FRONTEND_BUCKET}/..."
aws s3 sync "$ROOT_DIR/frontend/out" "s3://${FRONTEND_BUCKET}/" --delete --region "$AWS_REGION"

echo "Invalidating CloudFront cache (${INVALIDATION_PATHS})..."
INVALIDATION_ID="$(aws cloudfront create-invalidation \
  --distribution-id "$CLOUDFRONT_DISTRIBUTION_ID" \
  --paths "$INVALIDATION_PATHS" \
  --query 'Invalidation.Id' \
  --output text)"

echo "Created CloudFront invalidation: ${INVALIDATION_ID}"

if [[ "$WAIT_FOR_INVALIDATION" == "true" ]]; then
  echo "Waiting for CloudFront invalidation ${INVALIDATION_ID} to complete..."
  aws cloudfront wait invalidation-completed \
    --distribution-id "$CLOUDFRONT_DISTRIBUTION_ID" \
    --id "$INVALIDATION_ID"
fi

echo "Frontend deployment complete!"
