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

To deploy the latest `main` to production, run the **frontend-deploy** GitHub Actions workflow:
Actions > frontend-deploy > Run workflow, on branch `main`. It uses the Vercel CLI to pull the
project's settings and Production environment variables, build the app on the runner, and upload it
as a production deployment. The run's summary links to the deployment.

(A Deploy Hook was tried first. With Git deploys turned off it only queued a job and never created a
deployment, so the workflow no longer uses one.)

The workflow needs, under Settings > Secrets and variables > Actions:

- secret `VERCEL_TOKEN`: a Vercel access token scoped to the `jonssons-projects` team (Vercel >
  Account Settings > Tokens). It can deploy and read the project's environment variables, so keep it
  only in that secret and a password manager. Never commit it or paste it into an issue or chat. If it
  leaks, delete it in Vercel and create a new one.
- variable `VERCEL_ORG_ID`: the team ID (Vercel > Team Settings > General). It is set as an
  organization variable on jonssons-io, so it must stay available to this repository.
- variable `VERCEL_PROJECT_ID`: the project ID (Vercel > project-peach > Settings > General).

The workflow's Node version should match Vercel > project-peach > Settings > Build and Deployment >
Node.js Version.

**Environment variables.** `VITE_*` variables (`VITE_API_BASE_URL`, `VITE_CLERK_PUBLISHABLE_KEY`,
`VITE_VAPID_PUBLIC_KEY`, ...) are inlined into the bundle at build time. The workflow builds from
scratch with the Production values set in Vercel, so after changing one, just run it again.

**Rolling back.** Deployments > pick an older production deployment > ⋯ > Promote / Instant Rollback.
Redeploy rebuilds the same commit as the deployment you pick, so use the workflow to ship new
commits from `main`.

### At launch: turn automatic deploys back on

Remove the `git` block from `frontend/vercel.json` and merge that to `main`. From then on every
push to `main` deploys to production and every pull request gets a preview again. The
frontend-deploy workflow can stay for manual deploys, or be deleted together with the `VERCEL_TOKEN`
secret (delete the token in Vercel too).
