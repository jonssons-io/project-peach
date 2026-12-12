# Foodie frontend

The Vite/React app of Project Peach. See `CLAUDE.md` for how the code is organised.

## Deploying the frontend

The frontend is hosted on Vercel (project `project-peach`, team `jonssons-projects`).
The project's Root Directory is `frontend/`, so Vercel reads `frontend/vercel.json`.

### Until launch: deploys are manual

`frontend/vercel.json` sets `"git": { "deploymentEnabled": false }`. Vercel stays connected to the
GitHub repository, but pushes and pull requests no longer start a build. So there are no preview
deployments and no Vercel check on pull requests. We turned this off because the two coordinators'
pull requests used up the Hobby plan's 100 deployments a day.

To deploy the latest `main` to production, trigger the project's Deploy Hook (created under
Vercel > project-peach > Settings > Git > Deploy Hooks, branch `main`):

```sh
curl -X POST "<deploy hook URL>"
```

The Deploy Hook URL is a secret: anyone who has it can start a deploy. Keep it in a password
manager. Never commit it or paste it into an issue or chat.

Then watch the build under Vercel > project-peach > Deployments.

**Environment variables.** `VITE_*` variables (`VITE_API_BASE_URL`, `VITE_CLERK_PUBLISHABLE_KEY`,
`VITE_VAPID_PUBLIC_KEY`, ...) are inlined into the bundle at build time. A deploy picks up the
Production values set in Vercel. If you changed one of them, build without the cache: append
`?buildCache=false` to the hook URL, or in Deployments > ⋯ > Redeploy untick "Use existing Build Cache".

**Rolling back.** Deployments > pick an older production deployment > ⋯ > Promote / Instant Rollback.
Redeploy rebuilds the same commit as the deployment you pick, so use the Deploy Hook to ship new
commits from `main`.

### At launch: turn automatic deploys back on

Remove the `git` block from `frontend/vercel.json` and merge that to `main`. From then on every
push to `main` deploys to production and every pull request gets a preview again. The Deploy Hook
can stay for manual redeploys or be deleted in Settings > Git > Deploy Hooks.
