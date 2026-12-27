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
`http://localhost:8000`, and three fakes for the integration tests: `fake-push`, a push service, `fake-clerk`,
Clerk's Backend API, and `fake-google`, the Google Calendar API (published on a localhost port Docker picks, which
`scripts/run_integration_tests.sh` looks up). Compose doesn't read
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

### Take the stack down after use

A running stack holds memory, so start it when you're about to use it and take it down when you're done:

```bash
docker compose --env-file .env.local down     # add -v to delete its database too
```

Run it in the checkout the stack belongs to. Its containers have no restart policy, so a stack that was left up doesn't
come back when Docker starts again. `docker compose ls` lists the running stacks, and `docker compose ls -a` the stopped
ones too. Always take the stack down before deleting a worktree, with `-v`: compose can't find it once its directory and
`.env.local` are gone.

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

## Join links

A member makes a join link (`POST /api/v1/household/join-link`) and sends it to their partner; the partner opens it,
confirms (`POST /api/v1/join-links/preview`, then `/accept`), and the backend adds them to the household's Clerk
organization as `org:admin` through Clerk's Backend API with `CLERK_SECRET_KEY` (`app/clerk.py`).

- Preview and accept need a session token but **no active organization**: the only `/api/v1` routes that don't. They
  are on their own router in `app/main.py`, and `tests/unit/test_auth.py` fails if any other route skips the check.
- The token is 256 bits from `secrets`. Only its SHA-256 is stored (`join_links.token_hash`), so it is shown once, when
  the link is made. It travels in bodies only, never in a path, because request paths are logged.
- Accept locks the link's row (`SELECT … FOR UPDATE`) until it commits, Clerk call included, so a second accept, a
  replace or a delete of the same link waits and then finds it used or gone.
- **Locally**, compose sets `CLERK_API_URL` to `fake-clerk` (`tests/integration/fake_clerk_service.py`), which the
  API allows only with `APP_ENV=local`. To join through your Clerk development instance instead, remove that line and
  set a real `CLERK_SECRET_KEY`.

## Google Calendar

Built in #82. The household's dinners are written to one Google calendar picked in the settings, with the Google
account of the member who picked it (`connectedByUserId`).

- Google is reached only with members' tokens from Clerk: `GET /v1/users/{id}/oauth_access_tokens/oauth_google`
  (`app/clerk.py`), which Clerk refreshes. Tokens are fetched for each request or sync and never stored or logged.
  The frontend asks for the scopes `calendar.events` and `calendar.calendarlist.readonly` on demand (#83).
- `app/google_calendar.py` is the Google client, behind `GoogleCalendarClientProtocol`. It sorts failures into
  `GoogleAccessError` (reconnect), `GoogleCalendarRefused` (pick another calendar) and `GoogleError` (try later).
- `GET /api/v1/calendars` and the settings check (`app/services/calendar.py`) answer `422` with `calendarAccessMissing`
  or `calendarNotWritable`, and `500` when Google or Clerk can't be reached.
- The entries are written in the background by `app/calendar_worker.py`, which runs
  `app/services/calendar_sync.py` for a household after a request that changes them commits (`after_commit` in
  `app/db`), and for every household with a calendar every five minutes and at startup. A sync reconciles: it works
  out the entries the active plan should have from today on, compares them with `calendar_entries`, and writes only
  the difference. Event ids are derived from the household and the day, so a retry never duplicates an entry.
- A service that changes what entries show calls `calendar_sync.wake(household.id)` (plans, recipes, protein families
  and settings do). A change that doesn't is still picked up by the five-minute sweep.
- What only the household can fix is stored as the calendar's `problem` (`reconnect`, `calendarUnavailable`), and the
  sync leaves that calendar alone until someone saves it again.
- **Locally**, compose points `GOOGLE_CALENDAR_API_URL` at `fake-google` (`tests/integration/fake_google_service.py`)
  and `fake-clerk` hands out its tokens. Both are allowed only with `APP_ENV=local`.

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

The API image also carries its tag as `APP_VERSION` (a build argument), and `GET /health` reports it:
`{"status": "ok", "version": "sha-e1fff6159ac7"}`. An image built without it, such as the local stack's, reports
`local`. The version is the public image tag, so it reveals nothing new.

### Checking a release

After the homelab release PR merges, check production with no token and no sign-in:

```bash
git fetch origin
./scripts/check_release.sh sha-<12> [https://peach-api.jonssons.io]
```

It waits up to ten minutes (`RELEASE_WAIT_SECONDS`) for `/health` to report that tag while Komodo deploys, then
checks that every `/api/v1` operation in that commit's `openapi/peach.yaml` answers 401 without a token (not 404 or
405, so every route of the release exists), that an unknown `/api/v1` path is 404, and that `POST /webhooks/clerk`
without a signature is 400. One PASS or FAIL line per check, and exit 1 if any fails. CI runs the same script against
its own stack on every pull request.

- **Behaviour isn't checked here.** CI's integration tests prove it on the same image, against the contract. This
  only proves that the release is the one running, and that it is wired up.
- **Migrations need no check of their own.** In homelab's `peach/compose.yaml`, `api` depends on `liquibase` with
  `condition: service_completed_successfully`, so the new version answering `/health` means its changesets ran. When
  `/health` still reports the old tag after the wait, look at `peach-liquibase` in Komodo first.
- **A new route needs nothing added.** The script reads the routes from the contract, so a new `/api/v1` operation is
  checked as soon as it is in `peach.yaml`.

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
| `APP_VERSION` | api | The build `GET /health` reports: the image tag `sha-<12>`, set by the Dockerfile's build argument. `local` by default |
| `VAPID_PRIVATE_KEY` | api | Secret. Web push signing key, base64url (see "Web push") |
| `VAPID_PUBLIC_KEY` | api, `fake-push` | Its public key. The API refuses to start if it isn't from the same pair |
| `VAPID_SUBJECT` | api | `https://…` or `mailto:…`; production uses `https://peach.jonssons.io` |
| `LOCAL_PUSH_SERVICE_ORIGINS` | api | Local only. Set by compose to the fake push service |
| `CLERK_API_URL` | api | Local only; production uses the default, `https://api.clerk.com/v1`. Set by compose to the fake Clerk |
| `APP_URL` | api | The frontend's origin, for the links back from calendar entries. `https://` outside local; production uses `https://peach.jonssons.io`. Set by compose to `http://localhost:5173` |
| `GOOGLE_CALENDAR_API_URL` | api | Local only; production uses the default, `https://www.googleapis.com/calendar/v3`. Set by compose to the fake Google |
| `CALENDAR_SYNC_ENABLED` | api | Local only, `false` turns the background calendar sync off (the unit tests do) |
| `THAW_REMINDERS_ENABLED` | api | Local only, `false` turns the background thaw reminders off (the unit tests do) |
| `FREEZER_REMINDERS_ENABLED` | api | Local only, `false` turns the monthly freezer reminders off (the unit tests do) |
| `STASH_WORKER_ENABLED` | api | Local only, `false` turns the background stash pass off (it deducts the active plan's packs and eats what has passed; the unit tests turn it off) |

The container's health check is `python /app/scripts/healthcheck.py`, which calls `GET /health` on `PORT`.
