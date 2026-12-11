# Contributing to acAIcia

acAIcia is the Landscape Alliance (formerly CIFOR-ICRAF) AI research assistant —
a Vite + React 18 SPA over a FastAPI multi-agent RAG backend, with Supabase
(pgvector) storage and Railway hosting.

This is the short version. The authoritative detail lives in:
- [`docs/ci-cd.md`](docs/ci-cd.md) — the pipeline and how code reaches production.
- [`docs/sops/`](docs/sops/README.md) — the operating procedures (branching, change
  management, incidents, backups, ADRs).
- [`AGENTS.md`](AGENTS.md) — rules agents must follow.

## The one rule

**Production never auto-deploys. Every change lands through a pull request into
`staging`; production only moves via an explicit, human-approved promotion.**

```
feature branch ──PR──► staging ──(auto)──► STAGING ──► verify
                         │
       staging ──PR──► main (merge only) ──► promote.yml (gated) ──► PRODUCTION
```

- Never push directly to `main` or `staging` (a local hook + a guard workflow flag it).
- Never deploy to production from a feature branch. Never skip staging.

## Workflow

1. **Pick or file an issue.** Use the issue templates (bug / feature / task).
   Architecturally significant changes get an **ADR first** (see `docs/sops/adr-policy.md`).
2. **Branch:** `feat/<issue>-<name>`, `fix/<issue>-<name>`, `docs/<name>`,
   `chore/<name>`, `ci/<name>`.
3. **Commit** in [Conventional Commits](https://www.conventionalcommits.org/):
   `feat(scope): …`, `fix(scope): …`, `docs: …`, `refactor: …`, `test: …`,
   `chore: …`, `ci: …`. PR titles must be conventional too (CI enforces it).
4. **Run the gates** before pushing:
   ```bash
   ./scripts/check-gates.sh          # ADRs + pytest + frontend build
   ```
5. **Open a PR** against `staging` using the template. Link the issue (`Closes #N`).
   CI (`pr.yml`) must be green; a reviewer must approve.
6. **Merge** → `deploy-staging.yml` deploys staging automatically. Verify on
   staging (web **and** API).
7. **Promote**: merge `staging → main`, then dispatch `promote.yml` and approve
   the production gate.

## Definition of done

A change is not done until:

- [ ] Tests pass and cover the change (`.venv/bin/pytest tests/`, `npm run build`).
- [ ] Docs are updated (see [`docs/sops/change-management-deployment.md`](docs/sops/change-management-deployment.md)).
- [ ] An **ADR** exists for any architecturally significant decision.
- [ ] No secrets, keys or credentials are committed (CI runs a secret scan).

## Where things live

| Path | What |
|---|---|
| `backend/` | FastAPI backend (server, pipeline, core, config, evaluation) |
| `frontend/` | Vite + React 18 SPA |
| `ingestion/` | CPU document-ingestion CLI (see `docs/data_ingestion.md`) |
| `database/migrations/` | Versioned Supabase SQL migrations |
| `docs/` | All documentation (start at `docs/ci-cd.md` + `docs/architecture.md`) |
| `.github/` | CI workflows, issue/PR templates, CODEOWNERS, dependabot |
| `scripts/` | `check-gates.sh`, `check-adrs.sh`, `install-hooks.sh`, `setup-github-secrets.sh` |

## Reporting security issues

Do **not** open a public issue. Use the private advisory flow — see
[`SECURITY.md`](SECURITY.md).
