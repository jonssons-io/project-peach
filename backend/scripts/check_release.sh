#!/usr/bin/env bash
# Checks that a release is running and wired up, without a token: run it after a homelab release PR merges.
#
# Usage: ./scripts/check_release.sh <sha-tag> [base URL]
#   <sha-tag>   the tag the release deploys, sha-<12 hex> (or `local` for a stack built without one)
#   [base URL]  https://peach-api.jonssons.io by default
#
# Checks, one PASS or FAIL line each, and exits 1 if any fails:
#   - GET /health is 200 and reports <sha-tag>. It retries for RELEASE_WAIT_SECONDS (600 by default) while Komodo
#     deploys. Its migrations need no check of their own: the api container starts only after liquibase succeeds.
#   - every /api/v1 operation in that commit's openapi/peach.yaml answers 401 without a token, not 404 or 405, so
#     every route the release should have exists. An unknown /api/v1 path must be 404, so the 401s come from routes.
#   - POST /webhooks/clerk without a Svix signature is 400.
# Behaviour is proven by CI's integration tests on the same image; this only proves the release is the one running.
#
# The contract is read from the tag's commit (git show), so the routes checked are exactly the release's. With `local`
# it is the working copy's. Run `git fetch` first if the commit isn't in this checkout yet.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

EXPECTED="${1:-}"
BASE_URL="${2:-https://peach-api.jonssons.io}"
BASE_URL="${BASE_URL%/}"
WAIT_SECONDS="${RELEASE_WAIT_SECONDS:-600}"
INTERVAL_SECONDS=15
# A value for every path parameter. The token is checked before the parameters, so any value gives 401.
PLACEHOLDER_ID="00000000-0000-0000-0000-000000000000"

if [[ ! "$EXPECTED" =~ ^(sha-[0-9a-f]{12}|local)$ ]]; then
  echo "Usage: $0 <sha-tag> [base URL]   (the tag is sha- and 12 hex characters, or local)" >&2
  exit 2
fi

# ─── The contract of the release ───
if [[ "$EXPECTED" == local ]]; then
  CONTRACT="$(cat "$PROJECT_ROOT/openapi/peach.yaml")"
else
  COMMIT="${EXPECTED#sha-}"
  if ! CONTRACT="$(git -C "$PROJECT_ROOT" show "$COMMIT:backend/openapi/peach.yaml" 2>/dev/null)"; then
    echo "Commit $COMMIT isn't in this checkout. Run git fetch, then try again." >&2
    exit 2
  fi
fi

# "METHOD /api/v1/path" for every operation under paths:, path parameters filled in.
OPERATIONS="$(
  awk '
    /^paths:/ { in_paths = 1; next }
    in_paths && /^[^ #]/ { in_paths = 0 }
    !in_paths { next }
    /^  [^ #]/ { path = ($1 ~ /^\/api\/v1\//) ? substr($1, 1, length($1) - 1) : ""; next }
    path != "" && /^    (get|put|post|delete|patch):/ { method = $1; sub(/:$/, "", method); print toupper(method), path }
  ' <<<"$CONTRACT" | sed -E "s/\{[^}]+\}/$PLACEHOLDER_ID/g"
)"

# ─── Helpers ───
FAILED=0

pass() { printf 'PASS  %s\n' "$1"; }
fail() {
  printf 'FAIL  %s  (%s)\n' "$1" "$2"
  FAILED=$((FAILED + 1))
}

# Prints the status code, 000 when the API doesn't answer. Sends no token. The body goes to $BODY_FILE.
BODY_FILE="$(mktemp)"
trap 'rm -f "$BODY_FILE"' EXIT
status_of() {
  local method="$1" path="$2"
  shift 2
  curl -sS -o "$BODY_FILE" -w '%{http_code}' --max-time 10 -A peach-check-release/1 -X "$method" "$@" \
    "$BASE_URL$path" 2>/dev/null || true
}

expect_status() {
  local name="$1" want="$2" method="$3" path="$4"
  shift 4
  local got
  got="$(status_of "$method" "$path" "$@")"
  if [[ "$got" == "$want" ]]; then pass "$name"; else fail "$name" "got ${got/#000/no answer}"; fi
}

# ─── Checks ───
echo "Release checks for $EXPECTED against $BASE_URL"

# /health, retried until it reports the expected build or the wait is over.
deadline=$((SECONDS + WAIT_SECONDS))
attempt=0
while :; do
  code="$(status_of GET /health)"
  running="$(sed -nE 's/.*"version"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' "$BODY_FILE")"
  if [[ "$code" == 200 && "$running" == "$EXPECTED" ]]; then
    pass "GET /health is 200 and reports $EXPECTED"
    break
  fi
  seen="${running:-no version}"
  [[ "$code" == 200 ]] || seen="status ${code/#000/no answer}"
  if ((SECONDS >= deadline)); then
    waited="${WAIT_SECONDS}s"
    ((WAIT_SECONDS < 60)) || waited="$((WAIT_SECONDS / 60)) min"
    fail "GET /health is 200 and reports $EXPECTED" "after $waited it reports $seen"
    echo "The release isn't running, so nothing else was checked. Look at the stack peach in Komodo:" \
      "a failed peach-liquibase keeps the new api from starting."
    exit 1
  fi
  if ((attempt % 4 == 0)); then echo "      waiting for the deploy: /health reports $seen"; fi
  attempt=$((attempt + 1))
  sleep "$INTERVAL_SECONDS"
done

if [[ -z "$OPERATIONS" ]]; then
  fail "every /api/v1 operation is 401 without a token" "no operations found in peach.yaml"
else
  while read -r method path; do
    expect_status "$method $path is 401 without a token" 401 "$method" "$path"
  done <<<"$OPERATIONS"
fi

expect_status "GET /api/v1/no-such-route is 404" 404 GET /api/v1/no-such-route
expect_status "POST /webhooks/clerk without a signature is 400" 400 POST /webhooks/clerk \
  -H 'Content-Type: application/json' --data '{}'

if ((FAILED == 0)); then
  echo "All checks passed: $EXPECTED is running."
else
  echo "$FAILED check(s) failed."
  exit 1
fi
