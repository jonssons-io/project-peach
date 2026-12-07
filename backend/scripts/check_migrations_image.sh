#!/usr/bin/env bash
# Checks a peach-migrations image against the running local stack:
#   docker compose --env-file .env.local up -d --build
#   docker build -f migrations.Dockerfile -t peach-migrations .
#   ./scripts/check_migrations_image.sh peach-migrations
#
# 1. On the stack's database, already migrated by the liquibase service from the mounted liquibase/,
#    the image runs nothing. So the image records the same changeset paths as the mount does.
# 2. On a new, empty database, the image's first run applies every changeset, recorded exactly as
#    on the stack's database, and a second run applies nothing.
# CI runs this on every change to backend/.
set -euo pipefail

IMAGE="${1:?Usage: $0 <migrations image>}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="${ENV_FILE:-$PROJECT_ROOT/.env.local}"
SCRATCH_DB=migrations_image_check

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

cd "$PROJECT_ROOT"

compose() { docker compose --env-file "$ENV_FILE" "$@"; }
psql_in() { compose exec -T db psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -qtAc "$2"; }
# Every recorded changeset, one line each: id, author, the path Liquibase recorded and the checksum
recorded() { psql_in "$1" "SELECT id || ' ' || author || ' ' || filename || ' ' || md5sum FROM databasechangelog ORDER BY orderexecuted"; }

db_container="$(compose ps -q db)"
if [[ -z "$db_container" ]]; then
  echo "The stack's db isn't running. Start it with: docker compose --env-file $ENV_FILE up -d" >&2
  exit 1
fi
network="$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}' "$db_container")"

run_image() {
  echo "── $IMAGE update on database $1"
  LIQUIBASE_COMMAND_URL="jdbc:postgresql://db:5432/$1" \
  LIQUIBASE_COMMAND_USERNAME="$POSTGRES_USER" \
  LIQUIBASE_COMMAND_PASSWORD="$POSTGRES_PASSWORD" \
    docker run --rm --network "$network" \
      -e LIQUIBASE_COMMAND_URL -e LIQUIBASE_COMMAND_USERNAME -e LIQUIBASE_COMMAND_PASSWORD \
      "$IMAGE"
}

expect_same() {
  if [[ "$2" != "$3" ]]; then
    echo "FAIL: $1" >&2
    echo "Expected:" >&2
    echo "$2" >&2
    echo "Got:" >&2
    echo "$3" >&2
    exit 1
  fi
  echo "OK: $1"
}

drop_scratch() { psql_in postgres "DROP DATABASE IF EXISTS $SCRATCH_DB" >/dev/null; }
trap drop_scratch EXIT

# 1. The stack's database
expected="$(recorded "$POSTGRES_DB")"
if [[ -z "$expected" ]]; then
  echo "FAIL: $POSTGRES_DB records no changesets. Did the stack's liquibase service run?" >&2
  exit 1
fi
echo "Changesets recorded by the stack's liquibase service:"
echo "$expected"

run_image "$POSTGRES_DB"
expect_same "the image runs nothing on a database the mounted liquibase/ migrated" \
  "$expected" "$(recorded "$POSTGRES_DB")"

# 2. A new, empty database
drop_scratch
psql_in postgres "CREATE DATABASE $SCRATCH_DB" >/dev/null

run_image "$SCRATCH_DB"
expect_same "the image's first run on an empty database records the same changesets" \
  "$expected" "$(recorded "$SCRATCH_DB")"

run_image "$SCRATCH_DB"
expect_same "the image's second run on that database runs nothing" \
  "$expected" "$(recorded "$SCRATCH_DB")"
