#!/usr/bin/env bash
# Mint a local HS256 token that the API accepts when APP_ENV=local and LOCAL_JWT_SECRET is set.
# It is shaped like a version 2 Clerk session token, with the active organization (the household) in `o`.
# Usage: ./scripts/mint_local_jwt.sh [--user-id user_local_123] [--org-id org_local_123] [--org-role admin]
#                                    [--no-org] [--ttl 3600]
#   --org-id    the household, a Clerk organization id. Two users with the same --org-id share a household.
#   --org-role  the role without the `org:` prefix, as Clerk writes it in `o.rol`. Both members are admins.
#   --no-org    leave `o` out, like a session with no active organization. The API answers 403.
# Reads LOCAL_JWT_SECRET from the environment, or from .env.local when it isn't set.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

USER_ID="user_local_123"
ORG_ID="org_local_123"
ORG_ROLE="admin"
TTL="3600"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user-id)
      USER_ID="$2"
      shift 2
      ;;
    --org-id)
      ORG_ID="$2"
      shift 2
      ;;
    --org-role)
      ORG_ROLE="$2"
      shift 2
      ;;
    --no-org)
      ORG_ID=""
      shift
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
LOCAL_JWT_SECRET="$LOCAL_JWT_SECRET" USER_ID="$USER_ID" ORG_ID="$ORG_ID" ORG_ROLE="$ORG_ROLE" TTL="$TTL" \
  uv run python - <<'PY'
import os
import time

import jwt

now = int(time.time())
payload = {"sub": os.environ["USER_ID"], "iat": now, "exp": now + int(os.environ["TTL"]), "v": 2}
if os.environ["ORG_ID"]:
    payload["o"] = {"id": os.environ["ORG_ID"], "rol": os.environ["ORG_ROLE"]}
print(jwt.encode(payload, os.environ["LOCAL_JWT_SECRET"], algorithm="HS256"))
PY
