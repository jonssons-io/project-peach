# Sourced by the scripts that use the local compose stack, after they set PROJECT_ROOT (backend/ of this checkout)
# and STACK_ENV_FILE (its .env.local).
#
# Every checkout and git worktree runs its own stack, named by COMPOSE_PROJECT_NAME in its .env.local. If two of them
# use the same name, compose treats them as one stack, and a script in one would change the other's database.
# own_container stops the script when the running container was started from another directory.

# shellcheck shell=bash

compose() {
  docker compose --project-directory "$PROJECT_ROOT" -f "$PROJECT_ROOT/docker-compose.yml" \
    --env-file "$STACK_ENV_FILE" "$@"
}

# Prints the id of this checkout's running container for a compose service, or stops with the reason.
own_container() {
  local service="$1" id dir
  id="$(compose ps -q "$service")"
  if [[ -z "$id" ]]; then
    echo "This checkout's $service isn't running. Start it with: docker compose --env-file $STACK_ENV_FILE up -d" >&2
    return 1
  fi
  dir="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id")"
  if [[ "$(realpath -m "$dir")" != "$(realpath -m "$PROJECT_ROOT")" ]]; then
    echo "The running $service belongs to another checkout: $dir" >&2
    echo "It has the same COMPOSE_PROJECT_NAME as this one ($PROJECT_ROOT). Nothing was changed." >&2
    echo "Give this checkout its own COMPOSE_PROJECT_NAME in $STACK_ENV_FILE (README, Two stacks at once)." >&2
    return 1
  fi
  echo "$id"
}
