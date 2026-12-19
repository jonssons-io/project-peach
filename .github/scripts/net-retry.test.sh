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

# npm (issue jonssons-io/project-peach#322). The outputs are npm 11's, taken
# from real npm ci and npm install runs against a closed port, an unresolvable
# host, a blackholed address and a server that drops the connection.
npm_hangup='npm error code ECONNRESET
npm error errno ECONNRESET
npm error network request to https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz failed, reason: socket hang up
npm error network This is a problem related to network connectivity.
npm error network In most cases you are behind a proxy or have bad network settings.
npm error A complete log of this run can be found in: /home/runner/.npm/_logs/2026-12-19T13_02_07_386Z-debug-0.log'
npm_refused='npm error code ECONNREFUSED
npm error syscall connect
npm error errno ECONNREFUSED
npm error FetchError: request to https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz failed, reason: connect ECONNREFUSED 104.16.0.35:443
npm error     at ClientRequest.<anonymous> (/usr/lib/node_modules/npm/node_modules/minipass-fetch/lib/index.js:130:14)
npm error   code: '"'ECONNREFUSED'"','
npm_timeout='npm error code ETIMEDOUT
npm error syscall connect
npm error errno ETIMEDOUT
npm error network request to https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz failed, reason: connect ETIMEDOUT 104.16.0.35:443'
npm_eai_again='npm error code EAI_AGAIN
npm error syscall getaddrinfo
npm error errno EAI_AGAIN
npm error request to https://registry.npmjs.org/is-number failed, reason: getaddrinfo EAI_AGAIN registry.npmjs.org'
npm_enotfound='npm error code ENOTFOUND
npm error syscall getaddrinfo
npm error errno ENOTFOUND
npm error network request to https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz failed, reason: getaddrinfo ENOTFOUND registry.npmjs.org'
npm_503='npm error code E503
npm error 503 Service Unavailable - GET https://registry.npmjs.org/is-number'
npm6_hangup='npm ERR! code ECONNRESET
npm ERR! network request to https://registry.npmjs.org/is-number failed, reason: socket hang up'

check npm-socket-hang-up-then-ok 0 2 1 "$npm_hangup"
check npm-econnrefused-then-ok 0 2 1 "$npm_refused"
check npm-etimedout-then-ok 0 2 1 "$npm_timeout"
check npm-eai-again-twice-then-ok 0 3 1 "$npm_eai_again" "$npm_eai_again"
check npm-enotfound-then-ok 0 2 1 "$npm_enotfound"
check npm-503-then-ok 0 2 1 "$npm_503"
check npm-err-old-prefix-then-ok 0 2 1 "$npm6_hangup"
check npm-hang-up-every-time 1 4 1 "$npm_hangup" "$npm_hangup" "$npm_hangup" "$npm_hangup"

check npm-e404 1 1 1 'npm error code E404
npm error 404 Not Found - GET https://registry.npmjs.org/does-not-exist-pkg-322zz - Not found
npm error 404
npm error 404  The requested resource '"'does-not-exist-pkg-322zz@*'"' could not be found or you do not have permission to access it.'
check npm-etarget 1 1 1 'npm error code ETARGET
npm error notarget No matching version found for is-number@99.0.0.
npm error notarget In most cases you or one of your dependencies are requesting a package version that doesn'"'"'t exist.'
# shellcheck disable=SC2016 # the backticks are npm's own text, not a command
check npm-lockfile-out-of-sync 1 1 1 'npm error code EUSAGE
npm error
npm error `npm ci` can only install packages when your package.json and package-lock.json or npm-shrinkwrap.json are in sync. Please update your lock file with `npm install` before continuing.
npm error
npm error Missing: is-odd@3.0.1 from lock file
npm error
npm error   --fetch-timeout
npm error     Clean install a project'
# A failing lifecycle script: its own output is not an npm error line, but npm
# quotes its command line in the summary, so a script that names a network
# error must not be retried (found by the proof run of #322).
check npm-lifecycle-script-fails 7 1 7 'fetch failed: connect ECONNRESET socket hang up
npm error code 7
npm error path /home/runner/work/project-peach/project-peach/frontend
npm error command failed
npm error command sh -c echo '"'fetch failed: connect ECONNRESET socket hang up'"' >&2; exit 7'
# shellcheck disable=SC2016 # the backticks are npm's own text, not a command
check npm-test-prints-network-error 1 1 1 'FAIL src/api/client.test.ts > retries on ECONNRESET
Error: socket hang up
npm error Lifecycle script `test` failed with error:
npm error code 1
npm error command failed
npm error command sh -c vitest run'

if (( failures > 0 )); then
  echo "::error::net-retry self-test: $failures case(s) failed"
  exit 1
fi
echo "net-retry self-test: all cases passed"
