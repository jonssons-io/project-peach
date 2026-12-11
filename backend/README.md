# Peach backend

FastAPI and PostgreSQL API for Foodie, built the way luigi is: Python 3.12 with uv, async SQLAlchemy with asyncpg,
Router → Service → Repository, and Liquibase migrations.

## Layout

- `openapi/peach.yaml`: the API contract. Every API change starts here.
- `app/generated/models.py`: Pydantic models generated from the contract. Not committed and never edited by hand.
- `app/routers` → `app/services` → `app/repositories`, wired through `deps.py` in services and repositories.
  Routers stay thin, services hold the rules, repositories hold the SQL.
- `app/auth.py`: Clerk session tokens checked against Clerk's JWKS, plus local tokens when `APP_ENV=local`.
- `app/main.py`: Problem JSON errors, CORS, and the routes. Everything included in the `api_v1` router requires sign-in.
  `/health` is the only open endpoint.
- `liquibase/db.changelog-master.xml` with forward-only changesets in `liquibase/changelog/`.

## Run locally

Needs Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.local.example .env.local   # then set COMPOSE_PROJECT_NAME in it
docker compose --env-file .env.local up --build
```

`COMPOSE_PROJECT_NAME` names this checkout's stack: its containers, network, database volume and api image. Every
checkout and git worktree needs its own, or compose treats their stacks as one, and running compose or a script in one
changes the other's database. Use `peach` in the main checkout (the name it always had, so it keeps its database) and
`peach-<worktree>` in a worktree. Compose stops if it isn't set; without it every checkout would be named `backend`.

This starts `db` (Postgres), `liquibase` (applies the changelog once, then exits) and `api` on
`http://localhost:8000`. Compose doesn't read `.env.local` by itself, so always pass `--env-file .env.local`.
Each container gets only the variables in its own `environment:` block, and compose stops if one is missing.

```bash
curl http://localhost:8000/health
curl -H "Authorization: Bearer $(./scripts/mint_local_jwt.sh)" http://localhost:8000/api/v1/status
```

Interactive docs are at `http://localhost:8000/docs` (only when `APP_ENV=local`).

To run uvicorn on your machine instead, against the compose database:

```bash
uv sync
./scripts/generate-models.sh
docker compose --env-file .env.local up -d db liquibase
uv run uvicorn app.main:app --reload
```

The app reads `.env.local` itself here, and `DATABASE_URL` in it points at `localhost` on `DB_PORT`.

### Two stacks at once

Stacks with different `COMPOSE_PROJECT_NAME`s never share containers or data, but they can't both publish the same
host ports. To run a second one (another worktree, or next to luigi, which uses 5432 and 8000), give its `.env.local`
and `.env.test` free ports:

| File | Variable | Example |
|---|---|---|
| `.env.local` | `COMPOSE_PROJECT_NAME` | `peach-<worktree>` |
| `.env.local` | `DB_PORT` | `5442` |
| `.env.local` | `DATABASE_URL` (uvicorn on your machine only) | `postgresql+asyncpg://peach:peach@localhost:5442/peach` |
| `.env.local` | `PORT` | `8010` |
| `.env.test` | `LIVE_API_BASE_URL` | `http://localhost:8010` |

`docker ps` shows the ports already taken. If the frontend dev server of that worktree runs on another port than
5173, add its origin to `CORS_ALLOW_ORIGINS`, and point its `VITE_API_BASE_URL` at the new `PORT`.

`scripts/run_integration_tests.sh` and `scripts/check_migrations_image.sh` only use the stack of the checkout they are
in. They stop without changing anything if the running stack was started from another directory (two checkouts with
the same `COMPOSE_PROJECT_NAME`), and the integration tests also stop if `LIVE_API_BASE_URL` isn't this stack's port.

A stack is removed with `docker compose --env-file .env.local down` (add `-v` to delete its database too) in the
checkout it belongs to. Do that before deleting a worktree, since compose can't find the stack once its directory and
`.env.local` are gone; `docker compose ls` lists them all.

## Local sign-in tokens

`./scripts/mint_local_jwt.sh` prints an HS256 token signed with `LOCAL_JWT_SECRET` (from the environment, or from
`.env.local`). The API accepts these only when `APP_ENV=local`, and refuses to start with `LOCAL_JWT_SECRET` set
in any other environment.

```bash
./scripts/mint_local_jwt.sh --user-id user_local_123 --ttl 3600
```

Real Clerk tokens from the frontend work too, once `CLERK_ISSUER` is your Clerk development instance's Frontend API URL.

## Tests

```bash
./scripts/run_unit_tests.sh
```

Unit tests need no database: repositories are replaced by mocks and Clerk's JWKS by a test key.

```bash
cp .env.test.example .env.test   # LOCAL_JWT_SECRET must match .env.local
docker compose --env-file .env.local up -d --build
./scripts/run_integration_tests.sh
```

Integration tests call the running stack and check every documented response against `openapi/peach.yaml`.

```bash
docker build -f migrations.Dockerfile -t peach-migrations .
./scripts/check_migrations_image.sh peach-migrations
```

This checks the migrations image against the running stack: it must run nothing on the stack's database, and on a new
database its first run must record the same changesets and its second run nothing.

## Database changes

Add a new file under `liquibase/changelog/`, named `NNN-short-description.xml` with a changeset `id` of the same name
and `author="project-peach"`, and include it at the end of `db.changelog-master.xml`. Never edit a changeset that has
run anywhere. Tables and columns are `snake_case`. Then update the SQLAlchemy models in `app/db/models.py` to match.

## Images and CI

`.github/workflows/backend.yaml` runs on every pull request that touches `backend/`: Ruff, the unit tests, both image
builds, the integration tests against the compose stack, and the migrations image check. On a push to `main` (or a run
by hand) it then publishes two images from the same commit, both tagged `sha-<first 12 characters of the commit>`:

- `ghcr.io/jonssons-io/project-peach-api`, from `Dockerfile`
- `ghcr.io/jonssons-io/project-peach-migrations`, from `migrations.Dockerfile`: `liquibase/liquibase` with `liquibase/`
  copied to `/liquibase/changelog`, `LIQUIBASE_SEARCH_PATH` and `LIQUIBASE_COMMAND_CHANGELOG_FILE` set, and `update` as
  its command. It needs only `LIQUIBASE_COMMAND_URL`, `LIQUIBASE_COMMAND_USERNAME` and `LIQUIBASE_COMMAND_PASSWORD`.

Tags are never moved or pushed twice, and there is no `latest`. The run's summary gives both image lines with their
digests. Production runs these images from the homelab repo (`peach/compose.yaml`); a release is a homelab pull
request that sets both lines to the new tag and digests.

## Configuration

| Variable | Used by | Notes |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `db`, `liquibase`; compose builds the api's `DATABASE_URL` from them | The password must avoid `@ : / ? # % & $` |
| `COMPOSE_PROJECT_NAME` | compose | Names this checkout's stack. Different in every checkout and worktree |
| `DB_PORT` | compose port mapping | Host port for Postgres |
| `DATABASE_URL` | api | `postgresql+asyncpg://…` |
| `APP_ENV` | api | `local` or `prod` |
| `CLERK_SECRET_KEY`, `CLERK_ISSUER` | api | The issuer is the Clerk Frontend API URL; its `/.well-known/jwks.json` holds the signing keys |
| `LOCAL_JWT_SECRET` | api | Local only |
| `CORS_ALLOW_ORIGINS` | api | Comma-separated or a JSON array |
| `LOG_LEVEL`, `DEBUG` | api | `DEBUG=true` logs SQL |
| `PORT` | api, compose port mapping | Uvicorn's port inside the container and on the host, 8000 by default |

The container's health check is `python /app/scripts/healthcheck.py`, which calls `GET /health` on `PORT`.
