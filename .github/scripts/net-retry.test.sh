#!/usr/bin/env bash
# Self-test of net-retry.sh, run in CI before anything uses it. Each case is a
# fake command that fails with a recorded error output on its first calls and
# then succeeds; the test checks how many times net-retry ran it, the exit
# code it returned and that stdout passed through. Issue
# jonssons-io/project-peach#306; the same file lives in jonssons-io/homelab.

set -uo pipefail

retry="$(cd "$(dirname "$0")" && pwd)/net-retry.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export NET_RETRY_DELAYS="0 0 0"
failures=0

# The fake command: call N prints $dir/err.N to stderr and exits with
# $dir/code (default 1) when that file exists; otherwise it prints "ok" to
# stdout and exits 0.
cat > "$work/fake" <<'EOF'
#!/usr/bin/env bash
dir=$1
n=$(( $(cat "$dir/calls" 2> /dev/null || echo 0) + 1 ))
echo "$n" > "$dir/calls"
if [[ -f "$dir/err.$n" ]]; then
  cat "$dir/err.$n" >&2
  exit "$(cat "$dir/code" 2> /dev/null || echo 1)"
fi
echo ok
EOF
chmod +x "$work/fake"

# check NAME EXPECTED_STATUS EXPECTED_CALLS EXIT_CODE ERROR_OUTPUT...
# One ERROR_OUTPUT per failing call, in order; the call after the last one
# succeeds.
check() {
  local name=$1 want_status=$2 want_calls=$3 code=$4
  shift 4
  local dir="$work/$name" n=0 out status calls want_out=""
  mkdir -p "$dir"
  echo "$code" > "$dir/code"
  for text in "$@"; do
    n=$(( n + 1 ))
    printf '%s\n' "$text" > "$dir/err.$n"
  done
  out=$("$retry" "$work/fake" "$dir" 2> "$dir/stderr")
  status=$?
  calls=$(cat "$dir/calls")
  (( want_status == 0 )) && want_out=ok
  if [[ $status == "$want_status" && $calls == "$want_calls" && $out == "$want_out" ]]; then
    echo "ok: $name (exit $status after $calls attempt(s))"
  else
    echo "::error::net-retry self-test '$name': want exit $want_status after $want_calls attempt(s) with stdout '$want_out', got exit $status after $calls with '$out'"
    sed 's/^/    /' "$dir/stderr"
    failures=$(( failures + 1 ))
  fi
}

hub429='Error response from daemon: error from registry: failed to resolve reference "docker.io/moby/buildkit:buildx-stable-1": failed to authorize: failed to fetch oauth token: unexpected status from POST request to https://auth.docker.io/token: 429 Too Many Requests'
blob='#27 ERROR: error writing layer blob: not_found
------
 > exporting to GitHub Actions Cache:
------
ERROR: failed to build: failed to solve: error writing layer blob: not_found'
dns='docker: Error response from daemon: failed to resolve reference "ghcr.io/renovatebot/renovate:45.16.2": failed to do request: Head "https://ghcr.io/v2/renovatebot/renovate/manifests/45.16.2": dial tcp: lookup ghcr.io on 127.0.0.53:53: read udp 127.0.0.1:60158->127.0.0.53:53: i/o timeout'
refused='ERROR: failed to build: failed to solve: python:3.12-slim: failed to resolve source metadata for docker.io/library/python:3.12-slim: failed to do request: Head "https://registry-1.docker.io/v2/library/python/manifests/3.12-slim": dial tcp 127.0.0.1:443: connect: connection refused'
curl503='curl: (22) The requested URL returned error: 503'

# Network failures: retried until they pass, or four attempts in all.
check docker-hub-429-then-ok 0 2 1 "$hub429"
check cache-blob-not-found-twice-then-ok 0 3 1 "$blob" "$blob"
check connection-refused-then-ok 0 2 1 "$refused"
check curl-503-then-ok 0 2 22 "$curl503"
check dns-timeout-every-time 125 4 125 "$dns" "$dns" "$dns" "$dns"

# Real failures: returned on the first attempt, with the command's exit code.
check run-step-fails 1 1 1 '#12 [builder 5/7] RUN ./scripts/generate-models.sh
#12 0.412 curl: (7) Failed to connect to example.com port 443: connection refused
#12 ERROR: process "/bin/sh -c ./scripts/generate-models.sh" did not complete successfully: exit code: 7
------
 > [builder 5/7] RUN ./scripts/generate-models.sh:
0.412 curl: (7) Failed to connect to example.com port 443: connection refused
------
ERROR: failed to build: failed to solve: process "/bin/sh -c ./scripts/generate-models.sh" did not complete successfully: exit code: 7'
# The RUN step's own command line names a network error; BuildKit quotes it in
# the summary line (found by the proof run of #306).
check run-step-command-mentions-network 1 1 1 '#14 [runtime 5/9] RUN echo "deliberate failure: connection refused" && exit 3
#14 0.101 deliberate failure: connection refused
#14 ERROR: process "/bin/sh -c echo \"deliberate failure: connection refused\" && exit 3" did not complete successfully: exit code: 3
------
ERROR: failed to build: failed to solve: process "/bin/sh -c echo \"deliberate failure: connection refused\" && exit 3" did not complete successfully: exit code: 3'
check failing-test 2 1 2 'FAILED tests/unit/test_push.py::test_outcome[429-failed] - ConnectionRefusedError: connection refused
FAILED tests/unit/test_push.py::test_timeout - TimeoutError: i/o timeout
==== 2 failed, 400 passed in 12.3s ===='
check manifest-unknown 1 1 1 'Error response from daemon: manifest for ghcr.io/renovatebot/renovate:0.0.0 not found: manifest unknown: manifest unknown'
check unauthorized 1 1 1 'Error response from daemon: Get "https://registry-1.docker.io/v2/": unauthorized: incorrect username or password'
check curl-404 22 1 22 'curl: (22) The requested URL returned error: 404'
check compose-unhealthy 1 1 1 'container peach-api-1 is unhealthy
dependency failed to start: container peach-api-1 is unhealthy'

if (( failures > 0 )); then
  echo "::error::net-retry self-test: $failures case(s) failed"
  exit 1
fi
echo "net-retry self-test: all cases passed"
