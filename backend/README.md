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
cp .env.local.example .env.local
docker compose --env-file .env.local up --build
```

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

The app reads `.env.local` itself here, and `DATABASE_URL` in it points at `localhost`.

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

## Database changes

Add a new file under `liquibase/changelog/`, named `NNN-short-description.xml` with a changeset `id` of the same name
and `author="project-peach"`, and include it at the end of `db.changelog-master.xml`. Never edit a changeset that has
run anywhere. Tables and columns are `snake_case`. Then update the SQLAlchemy models in `app/db/models.py` to match.

## Configuration

| Variable | Used by | Notes |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `db`, `liquibase`; compose builds the api's `DATABASE_URL` from them | The password must avoid `@ : / ? # % & $` |
| `DB_PORT` | compose port mapping | Host port for Postgres |
| `DATABASE_URL` | api | `postgresql+asyncpg://…` |
| `APP_ENV` | api | `local` or `prod` |
| `CLERK_SECRET_KEY`, `CLERK_ISSUER` | api | The issuer is the Clerk Frontend API URL; its `/.well-known/jwks.json` holds the signing keys |
| `LOCAL_JWT_SECRET` | api | Local only |
| `CORS_ALLOW_ORIGINS` | api | Comma-separated or a JSON array |
| `LOG_LEVEL`, `DEBUG` | api | `DEBUG=true` logs SQL |
| `PORT` | api | Uvicorn's port inside the container, 8000 by default |

The container's health check is `python /app/scripts/healthcheck.py`, which calls `GET /health` on `PORT`.
