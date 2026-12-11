# SOP 002: Change Management & Deployment

- **Effective Date**: 2026-12-10
- **Status**: ACTIVE & MANDATORY
- **Applies to**: All Engineers, AI Coding Agents, CI/CD Workflows, Maintainers
- **Companion**: [`docs/ci-cd.md`](../ci-cd.md) (the mechanics this SOP governs)

---

## 1. Purpose

acAIcia serves active research workloads. Unverified schema mutations, retrieval
regressions, or an accidental production deploy directly harm researchers. This
SOP defines how changes move from idea to production **without ever bypassing
staging or review**.

---

## 2. The lifecycle (staging-first, gated production)

```
feature branch ──PR──► staging ──(auto)──► STAGING ──► verify
                          │
        staging ──PR──► main (merge only) ──► promote.yml (manual, gated) ──► PRODUCTION
```

1. **Branch** off `staging`.
2. **PR against `staging`** → `pr.yml` gates (title, secret scan, pytest, typecheck, ADRs).
3. **Merge to `staging`** → `deploy-staging.yml` auto-deploys the staging environment.
4. **Verify staging** — this is the gate. Nothing proceeds until staging is exercised.
5. **Promote** — merge `staging → main` (marks approved, deploys nothing), then
   dispatch `promote.yml` from `main` and approve the `production` environment gate.

---

## 3. Definition of done

A change is **not done** until all of the following hold:

- [ ] Tests pass and cover the change (`.venv/bin/pytest tests/`, `npm run build`).
- [ ] Docs are updated — endpoints → `docs/`; schema → `docs/database_schema.md`;
      ingestion → `docs/data_ingestion.md`; deploy → `docs/ci-cd.md`.
- [ ] An **ADR** exists for any architecturally significant change (SOP 005).
- [ ] No secrets, keys or credentials are committed (`gitleaks` in `pr.yml`).
- [ ] The change is verified on **staging** before promotion.

---

## 4. Database migrations

- Migrations are **forward-only and additive** (ADR 0010). Never edit or delete a
  merged migration; to reverse one, add a new forward migration.
- Every new table has `ALTER TABLE ... ENABLE ROW LEVEL SECURITY;` (deny-by-default).
- Schema changes ship **before** the code that depends on them (the API must
  never outrun its schema).

---

## 5. Production promotion rules

- Production only moves via `promote.yml` (manual `workflow_dispatch` + the
  `production` environment approval).
- A push to `main` deploys **nothing**.
- Never deploy to production from a feature branch, and never skip staging.
- Never hand-patch production. If a promotion fails, fix on a branch → staging →
  promote again.

---

## 6. Rollback

1. Identify the last good commit.
2. `git revert` on a branch → PR → staging → verify → promote.
3. Migrations normally stay (forward-only); only add a reversing migration if a
   schema change must be undone.

---

## 7. Downtime / disruption notice

Any deploy that can cause researcher-visible disruption is announced before it
starts and again when it completes (SOP 003 §4), with an ETA.
