#!/usr/bin/env bash
# Mint a local HS256 token that the API accepts when APP_ENV=local and LOCAL_JWT_SECRET is set.
# Usage: ./scripts/mint_local_jwt.sh [--user-id user_local_123] [--ttl 3600]
# Reads LOCAL_JWT_SECRET from the environment, or from .env.local when it isn't set.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

USER_ID="user_local_123"
TTL="3600"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user-id)
      USER_ID="$2"
      shift 2
      ;;
    --ttl)
      TTL="$2"
      shift 2
      ;;
    *)
      echo "Unknown arg: $1" >&2
      exit 1
      ;;
  esac
done

if [[ -z "${LOCAL_JWT_SECRET:-}" && -f "$PROJECT_ROOT/.env.local" ]]; then
  LOCAL_JWT_SECRET="$(sed -n 's/^LOCAL_JWT_SECRET=//p' "$PROJECT_ROOT/.env.local" | tail -n 1)"
fi

if [[ -z "${LOCAL_JWT_SECRET:-}" ]]; then
  echo "LOCAL_JWT_SECRET must be set in the environment or in .env.local" >&2
  exit 1
fi

cd "$PROJECT_ROOT"
LOCAL_JWT_SECRET="$LOCAL_JWT_SECRET" USER_ID="$USER_ID" TTL="$TTL" uv run python - <<'PY'
import os
import time

import jwt

now = int(time.time())
payload = {"sub": os.environ["USER_ID"], "iat": now, "exp": now + int(os.environ["TTL"])}
print(jwt.encode(payload, os.environ["LOCAL_JWT_SECRET"], algorithm="HS256"))
PY
