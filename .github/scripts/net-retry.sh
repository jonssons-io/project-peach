#!/usr/bin/env bash
# net-retry.sh COMMAND [ARG...]
#
# Runs COMMAND and retries it only when it failed on the network: a registry
# rate limit or 5xx, a timeout, a DNS failure, a dropped connection, or a lost
# layer blob. Any other failure (a failing RUN step, a missing image, a bad
# tag, an authentication error) is returned at once with COMMAND's own exit
# code. Issue jonssons-io/project-peach#306; the same file lives in
# jonssons-io/homelab, keep the two copies identical.
#
# Only COMMAND's error summary is classified: the lines of its stderr that
# start with "ERROR:", "Error response from daemon:", "docker: Error",
# "error:", "curl: (N)", "npm error" or "npm ERR!". BuildKit step output
# ("#12 0.4 ...") and anything a build or an npm lifecycle script prints never
# starts that way, so a test or a RUN step that prints "connection refused" is
# not mistaken for a network failure. A build step that exits non-zero
# ("process ... did not complete successfully") or a failing npm lifecycle
# script ("npm error command failed") is always a real failure, whatever its
# command line says. Issue jonssons-io/project-peach#322 added npm.
#
# stdout passes through untouched; stderr is shown as it comes and kept for
# the classification. stdin is not replayed, so pass secrets through the
# environment, never stdin.
#
# NET_RETRY_DELAYS: seconds to wait before each retry (default "15 45 90",
# so at most four attempts).

set -uo pipefail

if (( $# == 0 )); then
  echo "usage: net-retry.sh COMMAND [ARG...]" >&2
  exit 2
fi

read -r -a delays <<< "${NET_RETRY_DELAYS:-15 45 90}"

summary='^(ERROR|Error response from daemon|docker: Error|error|curl: \([0-9]+\)|npm error|npm ERR!)'
network='toomanyrequests|too many requests|returned error: (429|5[0-9][0-9])|500 Internal Server Error|502 Bad Gateway|503 Service Unavailable|504 Gateway Time-?out|i/o timeout|TLS handshake timeout|handshake failure|connection reset by peer|connection refused|broken pipe|unexpected EOF|no such host|Temporary failure in name resolution|server misbehaving|Could not resolve host|Failed to connect|Connection timed out|Operation timed out|Client\.Timeout exceeded|context deadline exceeded|error writing layer blob|blob upload unknown|blob upload invalid|ECONNRESET|ECONNREFUSED|ETIMEDOUT|EAI_AGAIN|ENOTFOUND|socket hang up|network request to [^ ]+ failed'

errors=$(mktemp)
trap 'rm -f "$errors"' EXIT

attempt=1
max=$(( ${#delays[@]} + 1 ))
while :; do
  # stdout goes to fd 3, our own stdout; stderr goes through tee into $errors
  # and back to our stderr.
  { "$@" 2>&1 1>&3 3>&- | tee "$errors" >&2 3>&-; status=${PIPESTATUS[0]}; } 3>&1
  if (( status == 0 )); then
    exit 0
  fi
  cause=""
  if ! grep -qE 'did not complete successfully|^npm (error|ERR!) command failed' "$errors"; then
    cause=$(grep -E "$summary" "$errors" | grep -m1 -oiE "$network")
  fi
  if [[ -z "$cause" ]]; then
    echo "net-retry: '$1' failed with exit code $status, not a network failure; not retried" >&2
    exit "$status"
  fi
  if (( attempt >= max )); then
    echo "::error::net-retry: '$1' failed on the network ($cause) $attempt times; giving up" >&2
    exit "$status"
  fi
  delay=${delays[attempt - 1]}
  echo "::warning::net-retry: '$1' failed on the network ($cause), attempt $attempt of $max; retrying in ${delay}s" >&2
  sleep "$delay"
  attempt=$(( attempt + 1 ))
done
