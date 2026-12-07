#!/usr/bin/env bash
# Integration tests against the running local stack:
#   docker compose --env-file .env.local up -d --build
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$PROJECT_ROOT/.env.test"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE. Create it from .env.test.example." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

cd "$PROJECT_ROOT"
./scripts/generate-models.sh
RUN_LIVE_API_TESTS=1 uv run pytest tests/integration -v "$@"
