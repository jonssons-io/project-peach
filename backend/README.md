# Peach backend

FastAPI and PostgreSQL API for Foodie, built the way luigi is: Python 3.12 with uv, async SQLAlchemy with asyncpg,
Router → Service → Repository, and Liquibase migrations.

## Layout

- `openapi/peach.yaml`: the API contract. Every API change starts here.
- `app/generated/models.py`: Pydantic models generated from the contract. Not committed and never edited by hand.
- `app/routers` → `app/services` → `app/repositories`, wired through `deps.py` in services and repositories.
  Routers stay thin, services hold the rules, repositories hold the SQL.
- `app/auth.py`: Clerk session tokens checked against Clerk's JWKS, plus local tokens when `APP_ENV=local`.
- `app/main.py`: Problem JSON errors, CORS, and the routes. Everything included in the `api_v1` router requires sign-in
  with an active household. `/health` is the only open endpoint.
- `app/household.py`: the current household. A household is a Clerk Organization, read from the session token's
  `o.id` claim, and its `households` row (keyed by that id) is created on its first request. Without an active
  organization the API answers 403. Routes take `CurrentHousehold` and pass `household.id` to their services, and
  every household-owned table has `household_id TEXT NOT NULL REFERENCES households (id)`.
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

This starts `db` (Postgres), `liquibase` (applies the changelog once, then exits), `api` on
`http://localhost:8000`, and `fake-push`, a fake push service for the integration tests. Compose doesn't read
`.env.local` by itself, so always pass `--env-file .env.local`.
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

Every `/api/v1` endpoint needs an active household, so the token is shaped like a version 2 Clerk session token,
with the household's Clerk organization id in `o.id` (default `org_local_123`). Two users with the same
`--org-id` share a household. `--no-org` mints a valid token without one, which the API answers with 403.

```bash
./scripts/mint_local_jwt.sh --user-id user_local_123 --org-id org_local_123 --ttl 3600
./scripts/mint_local_jwt.sh --no-org
```

Real Clerk tokens from the frontend work too, once `CLERK_ISSUER` is your Clerk development instance's Frontend API URL.

## Production smoke checks

After a release, `scripts/smoke_prod.py` checks the live API as a dedicated smoke-test user:

```bash
python3 scripts/smoke_prod.py                       # https://peach-api.jonssons.io, ~/.config/peach/smoke-token
python3 scripts/smoke_prod.py --base-url http://localhost:8008 --token-file /path/to/token
```

It prints one line per check, PASS, FAIL or SKIP, and exits 1 if any check fails (2 when the token file can't be
used). It checks that `/health` answers, that a missing, invalid or forged token is 401, that an unsigned Clerk webhook
is 400, that the smoke token reads `/api/v1/settings` and every resource's list, and that a duplicate ingredient name
is 409 `duplicateName`. Standard library only, so any Python 3.11+ runs it, without `uv`.

- **The token is never printed**, not in a check line or an error, and the script has no debug mode that shows headers.
  Don't add one. An expired token stops the run with "token expired, mint a new one".
- **It cleans up after itself.** What it creates is named `smoke-<timestamp>-…` and deleted in the same run, and the
  next run deletes any `smoke-` ingredient an interrupted run left behind. The one row it keeps is the store category
  `smoke`, because store categories can't be deleted; it is created once and reused.
- **It only touches the smoke household**, because the household always comes from the token.

### The smoke-test user

The production Clerk instance has a dedicated smoke-test user with its own household, never a member of the real one,
and a JWT template `smoke` with a longer lifetime and the claim `"o": {"id": "{{org.id}}"}`, so the token names the
household like a v2 session token does. To mint a new token when it expires:

1. Sign in to https://peach.jonssons.io as the smoke user, with its household active.
2. In the browser console, run `await Clerk.session.getToken({ template: 'smoke' })` and copy the token.
3. Save it outside the repo, readable only by you: run
   `mkdir -p ~/.config/peach && (umask 077 && cat > ~/.config/peach/smoke-token)`, paste the token, press Enter and
   then Ctrl-D. The script warns if the file can be read by anyone else.

Never put the token in the repo, a PR, an issue, CI or a chat. Locally, a token from `./scripts/mint_local_jwt.sh`
works the same way, and the forged-signature check is skipped because local tokens aren't signed by Clerk.

### Adding a check

Every new resource gets a check in the same PR that makes it live. A read is one line: add its list path to
`READ_PATHS`. A rule worth checking with a write follows `check_duplicate_ingredient`: create with a `smoke-` name
built from `run_id`, append its delete to `cleanup` straight after it is created, then check. Extend
`check_nothing_left` when the new resource can be left behind, and never call anything that reaches outside the
household (no real pushes, no signed webhooks). `tests/unit/test_smoke_prod.py` runs the script against a fake API.

## Tests

```bash
./scripts/run_unit_tests.sh
```

Unit tests need no database: repositories are replaced by mocks and Clerk's JWKS by a test key.

```bash
cp .env.test.example .env.test   # LOCAL_JWT_SECRET must match .env.local, LIVE_DATABASE_URL its DB_PORT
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

## Web push

Devices store their push subscription with `POST /api/v1/push/subscriptions`, and `POST /api/v1/push/test` sends a
test notification to every device in the household. The backend encrypts each push for the device and signs it with
its VAPID key (pywebpush). Subscriptions the push service answers 404 or 410 for are deleted.

- Only `https` endpoints on the real push services are accepted (Apple, Google's FCM, Mozilla and Microsoft;
  `KNOWN_PUSH_SERVICE_HOSTS` in `app/services/push.py`), so a user can't make the server call other addresses.
- Local compose runs `fake-push` (`tests/integration/fake_push_service.py`), a fake push service the integration
  tests subscribe to. `LOCAL_PUSH_SERVICE_ORIGINS` lets the API send to it, and only with `APP_ENV=local`.

### VAPID keys

Every environment has its own key pair, and the frontend must use the same public key (`VITE_VAPID_PUBLIC_KEY`),
because a subscription is tied to the public key it was made with. Make a pair with:

```bash
uv run python -m app.vapid
```

It prints `VAPID_PRIVATE_KEY=…` and `VAPID_PUBLIC_KEY=…`, base64url without padding, the same format as
`npx web-push generate-vapid-keys`. The private key is a secret.

- **Locally**, `.env.local.example` has an example pair so the stack and CI start. It is public, so make your own
  before subscribing a real browser to your local API, and put its public key in `frontend/.env.local` too.
- **In production**, the private key is the Komodo secret `PEACH_VAPID_PRIVATE_KEY`, and the public key and subject
  are literals in homelab's `peach/compose.yaml`. The public key is also `VITE_VAPID_PUBLIC_KEY` in Vercel.

Changing the pair later breaks every stored subscription: the devices must turn notifications on again.

To send a test push by hand against the local stack:

```bash
curl -X POST -H "Authorization: Bearer $(./scripts/mint_local_jwt.sh)" http://localhost:8000/api/v1/push/test
```

## Clerk webhook

Clerk calls `POST /webhooks/clerk` when an organization is deleted, for example when someone who joins another
household deletes their old one. The backend then deletes that household and everything it owns. It sits outside
`/api/v1` and has no session token: it is trusted only when its Svix signature matches `CLERK_WEBHOOK_SIGNING_SECRET`
(`app/clerk_webhook.py`), with a timestamp within five minutes. Other event types are answered 204 and ignored, and so
is an organization with no household here, so Clerk's retries are harmless.

- **Locally**, `.env.local.example` and `.env.test.example` share an example secret, so the integration tests can sign
  events. Clerk can't reach a local stack, so nothing else calls it.
- **In production**, the endpoint is `https://peach-api.jonssons.io/webhooks/clerk`, subscribed to
  `organization.deleted` in the Clerk production dashboard (Webhooks). Its signing secret is the Komodo secret
  `PEACH_CLERK_WEBHOOK_SIGNING_SECRET`.

To send a signed event by hand to the local stack (the household id is the `org_…` id):

```bash
uv run python - org_replace_me <<'PY'
import json, os, sys, time, httpx
from app.clerk_webhook import sign, signing_key
body = json.dumps({"type": "organization.deleted", "data": {"id": sys.argv[1]}}).encode()
key, ts = signing_key(os.environ["CLERK_WEBHOOK_SIGNING_SECRET"]), str(int(time.time()))
headers = {"svix-id": "msg_manual", "svix-timestamp": ts, "svix-signature": "v1," + sign(key, "msg_manual", ts, body)}
print(httpx.post(f"http://localhost:{os.environ.get('PORT', '8000')}/webhooks/clerk", content=body, headers=headers))
PY
```

with `CLERK_WEBHOOK_SIGNING_SECRET` (and `PORT`, if not 8000) exported from `.env.local`.

## Database changes

Add a new file under `liquibase/changelog/`, named `NNN-short-description.xml` with a changeset `id` of the same name
and `author="project-peach"`, and include it at the end of `db.changelog-master.xml`. Never edit a changeset that has
run anywhere. Tables and columns are `snake_case`. Then update the SQLAlchemy models in `app/db/models.py` to match.

A table that holds household data has `household_id TEXT NOT NULL REFERENCES households (id) ON DELETE CASCADE`, so
deleting a household deletes it too. `tests/integration/test_household_delete_flow.py` fails on a table without it,
and on a household table its end-to-end test doesn't fill: add a row for the new table to its `_fill`.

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
| `CLERK_WEBHOOK_SIGNING_SECRET` | api | Secret. The Clerk webhook endpoint's signing secret, `whsec_…` (see "Clerk webhook") |
| `LOCAL_JWT_SECRET` | api | Local only |
| `CORS_ALLOW_ORIGINS` | api | Comma-separated or a JSON array |
| `LOG_LEVEL`, `DEBUG` | api | `DEBUG=true` logs SQL |
| `PORT` | api, compose port mapping | Uvicorn's port inside the container and on the host, 8000 by default |
| `VAPID_PRIVATE_KEY` | api | Secret. Web push signing key, base64url (see "Web push") |
| `VAPID_PUBLIC_KEY` | api, `fake-push` | Its public key. The API refuses to start if it isn't from the same pair |
| `VAPID_SUBJECT` | api | `https://…` or `mailto:…`; production uses `https://peach.jonssons.io` |
| `LOCAL_PUSH_SERVICE_ORIGINS` | api | Local only. Set by compose to the fake push service |

The container's health check is `python /app/scripts/healthcheck.py`, which calls `GET /health` on `PORT`.
