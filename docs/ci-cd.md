# acAIcia CI/CD — Staging-First Pipeline

**The rule: production never auto-deploys. `staging` auto-deploys to the staging
environment; production only moves via an explicit, human-approved promotion.**

```
feature branch ──PR──► staging ──(auto)──► STAGING env ──► verify
                                                   │
                      staging ──PR──► main (merge only, no auto-deploy)
                                                   │
                              promote.yml (manual, gated) ──► PRODUCTION env
```

## TL;DR — how a change reaches production

1. **Branch** off `staging` (`feat/…`, `fix/…`, `docs/…`, `chore/…`, `ci/…`).
2. **Open a PR against `staging`.** `pr.yml` runs the Conventional-PR-title
   gate, a `gitleaks` secret scan, the backend pytest suite, frontend typecheck,
   and ADR validation. `eval-gate.yml` runs retrieval regression checks.
   Nothing is deployed by a PR.
3. **Merge to `staging`.** `deploy-staging.yml` fires: re-runs tests, builds the
   frontend, deploys to the Railway `staging` environment, and smoke-tests it.
4. **Verify on staging** at `https://acaicia-staging.up.railway.app` (frontend)
   and `https://acaicia-backend-staging.up.railway.app` (API).
5. **Promote to production (manual, gated).** Open a `staging → main` PR and
   merge it (marks the code approved; deploys nothing). Then dispatch
   **Promote to Production** from `main` and approve the `production`
   environment gate:
   ```bash
   gh workflow run "Promote to Production" --ref main
   ```
6. **Verify production**: `/settings` on the prod API and `https://acaicia.org`.

**Golden rules:**

- Never deploy to production from a feature branch.
- Never let a push to `main` deploy anything. `main` = "approved", not "deployed".
- If staging fails, fix on a branch → PR → staging redeploys. Production is untouched.
- If a production promotion fails, do not patch by hand — fix on a branch, let
  staging verify, then promote again.

## Environments

| Layer | Staging | Production |
|---|---|---|
| Frontend (Railway) | `acAIcia` → `https://acaicia-staging.up.railway.app` | `acAIcia` → `https://acaicia.org` |
| Backend (Railway) | `acAIcia Backend` → `https://acaicia-backend-staging.up.railway.app` | `acAIcia Backend` → `https://acaicia-backend-production.up.railway.app` |
| Database (Supabase) | ⚠️ **not yet separated** — shares the production project | production project |
| LLM (Mistral) | ⚠️ optional separate key (`MISTRAL_API_KEY_STAGING`) | `MISTRAL_API_KEY` |

- The Railway `staging` environment was **forked from production**, so it starts
  with production's env vars. Replace any var that should differ per environment
  (Supabase, Mistral, `ADMIN_API_KEY`) with a staging-specific value.
- **Supabase has no staging project yet.** Until one exists, staging reads/writes
  the production Supabase — acceptable only for non-destructive smoke tests, not
  for schema experiments. See "Open gaps" below.

## Workflows

### `pr.yml` — every pull request
- Conventional PR title (`type(scope): subject`).
- `gitleaks` secret scan on the PR's commits.
- Frontend `tsc -b` typecheck.
- Backend `pytest tests/`.
- ADR validation (`scripts/check-adrs.sh`).
- **Nothing is deployed by a PR.**

### `deploy-staging.yml` — every push to `staging` (automatic)
Tests + frontend build, then `railway up --environment staging`, then a smoke
test. Production is untouched by this workflow.

### `promote.yml` — manual promotion to production (gated)
`workflow_dispatch` only, guarded by the GitHub `production` environment
(required reviewer). Runs tests + frontend build, then
`railway up --environment production`, then a smoke test. **This is the only
path to production.**

### `main-guard.yml` — every push to `main`/`staging` (detective)
Fails and files a `process-violation` issue if a commit did not arrive via a
pull request. It is *detective* — the local `pre-push` hook is the first line of
defence, and branch protection is the preventive control (see below).

### `eval-gate.yml` — PR retrieval-regression gate
Runs the evaluation suite against a smoke subset on PRs to `staging`/`main`.

### `branch-hygiene.yml` — weekly
Deletes branches whose PR is already merged and reports stragglers/stale PRs.

## Branch & ref lifecycle

**Two long-lived branches: `staging` and `main`.** Everything else is a PR
branch, deleted on merge (`delete_branch_on_merge=true`).

| Ref | Meaning | Moved by |
|---|---|---|
| `staging` | integration branch; auto-deploys the staging environment | PR merges |
| `main` | "approved for production" ref; deploys nothing on its own | PR merges (`staging → main`) |
| `feat/*` `fix/*` `docs/*` `chore/*` `ci/*` | ephemeral | authors |

Rules:

- Branch names: `feat/<issue>-<slug>`, `fix/<issue>-<slug>`, `docs/<slug>`, etc.
  The PR title is the Conventional Commit; the branch name is for humans.
- Never delete `main` or `staging`.
- Dependency updates arrive as PRs (`.github/dependabot.yml`): pip (root +
  ingestion), npm (frontend), GitHub Actions, Docker. Majors are manual.

## Branch protection & separation of duties

This repository is **public**, so GitHub branch protection/rulesets are
available (unlike a private free-plan repo). Enable them on **both** `main` and
`staging`:

- ✅ Require a pull request before merging (≥ 1 approval)
- ✅ Dismiss stale approvals on new commits
- ✅ Require review from Code Owners (uses `.github/CODEOWNERS`)
- ✅ Require status checks: `Backend Pytest Suite`, `Lint & Typecheck (Frontend)`,
  `ADR validation`, `Secret scan`, `Conventional PR title`
- ✅ Require linear history
- ✅ Do not allow bypassing the above settings

Also configure the GitHub **`production` environment** with a required reviewer
(this is the human gate on `promote.yml`). On a solo-maintainer project, record
in the PR when one person performs two roles (committer/approver/deployer).

> These are config changes in the GitHub UI (or via `gh api`); see the setup
> note in "Open gaps" below.

## Rolling back a bad production deploy

Production is only ever a *previous good commit* away. Never hand-patch prod.

1. Identify the last good commit (`git log -1` before the bad merge).
2. Revert through the pipeline (never force-push):
   ```bash
   git switch -c fix/revert-<what>
   git revert --no-edit <bad-sha>
   git push -u origin fix/revert-<what>
   # PR → staging → verify → staging→main PR → promote.yml
   ```
3. **Migrations are forward-only and additive** (ADR 0010 / `docs/database_schema.md`).
   A code revert is normally safe without a schema rollback; if a migration must
   be undone, add a *new forward* migration that reverses it. Never edit or
   delete a merged migration.

## Local git hooks

```bash
scripts/install-hooks.sh   # sets core.hooksPath=.githooks
```

The `pre-push` hook refuses direct pushes to `main`/`staging`
(`ALLOW_MAIN_PUSH=1` is the documented emergency override).

Run all PR gates locally before pushing:

```bash
./scripts/check-gates.sh   # ADRs + pytest + frontend build
```

## Required GitHub secrets & variables

Run `scripts/setup-github-secrets.sh` to seed what the machine can reach, then
finish the rest by hand.

| Secret / Variable | Who creates it | Purpose |
|---|---|---|
| `RAILWAY_TOKEN_STAGING` | **you** (Railway → Tokens) | deploy to the `staging` environment |
| `RAILWAY_TOKEN_PRODUCTION` | **you** (Railway → Tokens) | deploy to the `production` environment |
| `SUPABASE_URL`, `SUPABASE_KEY` | machine (from `backend/.env`) | eval-gate + tests (service-role) |
| `MISTRAL_API_KEY` | machine (from `backend/.env`) | eval-gate + tests |
| `ADMIN_API_KEY` | machine (generated) | CI test fallback |
| `API_URL_STAGING` (var) | machine | smoke-test URL |
| `API_URL_PRODUCTION` (var) | machine | smoke-test URL |
| `RAILWAY_PROJECT_ID` / `*_ENV_ID` (var) | machine | non-secret refs |

> Railway project tokens are scoped per environment and **cannot be minted from
> the CLI** — they must be created in the Railway dashboard (project → Settings →
> Tokens). If a Railway deploy is the only red job, check the token (tokens
> silently expire).

Runtime secrets (Supabase, Mistral, `ADMIN_API_KEY`) live in **Railway env
vars** per environment — never in git and never in GitHub (GitHub holds only
what CI/tests/eval need).

## Local conventions that keep the pipeline safe

- DB changes = a new `database/migrations/NNN_*.sql`, idempotent, forward-only,
  with `ENABLE ROW LEVEL SECURITY` on every new table (ADR 0010). Applied to
  Supabase via the SQL editor / migrations.
- Never deploy to production from a laptop (`railway up --environment production`
  is the pipeline's job).
- Remove the **git-source** from the Railway production frontend service so the
  pipeline's `railway up` is the single deploy path (a git-source auto-deploys on
  push to `main`, which defeats the gated promotion).

## Environments & build-time config notes

- The frontend bakes its backend URL at **build time** via `VITE_API_BASE_URL`
  (see `frontend/src/api/client.ts` and the root `Dockerfile`'s `ARG
  VITE_API_BASE_URL`). Each environment's frontend service must set it to its own
  backend. The staging environment is forked from production, so **after every
  fork you must re-point** `VITE_API_BASE_URL`, `BACKEND_URL`, and the backend's
  `ACAICIA_BACKEND_URL` at the staging URLs.

## Open gaps (tracked, not blockers)

1. **Supabase staging isolation — blocked on the free plan.** Supabase
   development branching (`create_branch`) returns *"Branching is supported only
   on the Pro plan or above"*, and the management API / CLI are not authenticated
   on this machine. On the free tier, **staging shares the production Supabase**
   (schema + data). This means a fresh isolated branch would also be empty (no
   corpus), so retrieval can only be tested against the shared prod corpus anyway.
   Treat staging as **non-destructive smoke tests only**; re-visit a dedicated
   staging project + corpus re-ingest when Pro is available.
2. **Railway project tokens** — create `RAILWAY_TOKEN_STAGING` / `_PRODUCTION`
   in the Railway dashboard and set them as GitHub secrets.
3. **GitHub governance toggles** — enable branch protection/rulesets on
   `main`+`staging` and add a required reviewer to the `production` environment.
4. **Mistral** — a single `MISTRAL_API_KEY` is shared across staging and
   production (accepted). A separate `MISTRAL_API_KEY_STAGING` remains optional.
