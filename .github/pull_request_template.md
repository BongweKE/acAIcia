<!--
Title must be a Conventional Commit, e.g. "fix(citation): strip duplicate References".
CI (pr.yml) enforces this. Fill every section; delete nothing without replacing it.
-->

## What & why

<!-- One paragraph: the problem and the change. Link the issue: "Closes #123". -->

Closes #

## How it was verified

<!-- Concrete evidence, not "tested locally". -->

- [ ] `./scripts/check-gates.sh` passes locally (ADRs + pytest + frontend build)
- [ ] Backend: `.venv/bin/pytest tests/` green
- [ ] Frontend: `cd frontend && npm run build` clean (0 TS errors)
- [ ] Verified on **staging** (API + web) before requesting promotion
- [ ] New/updated tests cover the change

## Risk & rollback

<!-- Blast radius. How do we revert? Any migration? Any env var change? -->

- Risk level: <!-- low / medium / high -->
- Rollback: <!-- revert commit → PR → staging → gated promote, or "no data change" -->

## Decision & docs (required — a feature is not done until these are checked)

- [ ] Docs updated (`docs/architecture.md`, `docs/data_ingestion.md`, `docs/database_schema.md`, `docs/frontend.md`, `docs/ci-cd.md`, `docs/sops/`)
- [ ] Decision: <!-- ADR-NNNN for any architecturally significant change, else "n/a" -->
- [ ] No secrets, keys or credentials committed (CI runs a secret scan)

## Deployment notes

<!-- Migrations? New Railway/GitHub env vars? Ordering constraints? "None" if trivial. -->

## Screenshots / evidence

<!-- Before/after for UI changes. -->
