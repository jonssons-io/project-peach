#!/usr/bin/env bash
# Checks that the live shopping WebSocket (#237) can be reached through the public path, without a token: an upgrade
# request with no token must be answered by the API itself with 401 Problem JSON, which shows that the Cloudflare
# tunnel passes the Upgrade headers on to the API and that the route exists. With no tunnel in the way, or a tunnel
# that dropped the upgrade, the answer would be something else (404, 400 or no answer).
#
# Usage: ./scripts/check_live_upgrade.sh [base URL]   (https://peach-api.jonssons.io by default)
# Not part of check_release.sh. It proves the path, not the push: the push is proven by the integration tests on the
# same image. Exits 1 if the check fails.
set -euo pipefail

BASE_URL="${1:-https://peach-api.jonssons.io}"
BASE_URL="${BASE_URL%/}"
URL="$BASE_URL/api/v1/shopping-lists/live"
BODY_FILE="$(mktemp)"
trap 'rm -f "$BODY_FILE"' EXIT

status="$(curl -sS --http1.1 -o "$BODY_FILE" -w '%{http_code} %{content_type}' --max-time 15 -A peach-check-live/1 \
  -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
  -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' -H 'Sec-WebSocket-Protocol: peach.v1' "$URL" || true)"

if [[ "$status" == "401 application/problem+json"* ]]; then
  echo "PASS  an upgrade without a token is answered 401 Problem JSON by the API ($URL)"
else
  echo "FAIL  an upgrade without a token should be 401 application/problem+json  (got: ${status:-no answer})"
  head -c 300 "$BODY_FILE" 2>/dev/null || true
  echo
  exit 1
fi
