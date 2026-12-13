#!/usr/bin/env bash
# Integration tests against this checkout's running local stack:
#   docker compose --env-file .env.local up -d --build
# Stops if that stack's api was started from another checkout, or doesn't publish the port in LIVE_API_BASE_URL,
# so the tests never write to another checkout's database.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$PROJECT_ROOT/.env.test"
STACK_ENV_FILE="$PROJECT_ROOT/.env.local"

for file in "$ENV_FILE" "$STACK_ENV_FILE"; do
  if [[ ! -f "$file" ]]; then
    echo "Missing $file. Create it from $(basename "$file").example." >&2
    exit 1
  fi
done

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

cd "$PROJECT_ROOT"
# shellcheck source=local_stack.sh
source "$SCRIPT_DIR/local_stack.sh"

api_container="$(own_container api)"
if [[ ! "$LIVE_API_BASE_URL" =~ ^https?://[^/]+:([0-9]+)(/|$) ]]; then
  echo "LIVE_API_BASE_URL in $ENV_FILE needs an explicit port, the PORT in .env.local: $LIVE_API_BASE_URL" >&2
  exit 1
fi
api_port="${BASH_REMATCH[1]}"
if ! docker port "$api_container" | grep -Eq ":$api_port\$"; then
  echo "This checkout's api doesn't publish port $api_port from LIVE_API_BASE_URL in $ENV_FILE." >&2
  echo "Its ports: $(docker port "$api_container" | tr '\n' ' ')" >&2
  echo "Make LIVE_API_BASE_URL use the PORT in .env.local." >&2
  exit 1
fi

# The fake Google's published port is picked by Docker. The calendar tests read what the API wrote there.
fake_google_address="$(docker port "$(own_container fake-google)" 8080/tcp | head -n 1)"
export LIVE_FAKE_GOOGLE_URL="http://$fake_google_address"

./scripts/generate-models.sh
RUN_LIVE_API_TESTS=1 uv run pytest tests/integration -v "$@"
