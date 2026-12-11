# SOP 004: Backup & Disaster Recovery

- **Effective Date**: 2026-12-10
- **Status**: ACTIVE
- **Applies to**: Maintainers responsible for data continuity

---

## 1. Purpose

acAIcia's corpus (`documents_catalog`, `document_embeddings`), semantic cache,
query telemetry, and evaluation data live in Supabase. Losing the corpus means
re-ingesting every publication; losing the embeddings means re-embedding ~21k
chunks. This SOP defines the backup posture and how recovery is proven.

---

## 2. Backup posture

- **Primary**: Supabase automated **daily backups** + **Point-in-Time Recovery**
  (PITR), enabled on the production project.
- **Secondary (off-site)**: a periodic `pg_dump` of the production schema +
  `documents_catalog` metadata (the highest-value, non-recoverable-by-code data)
  exported to cold storage. Chunk text is reproducible via re-ingestion; the
  *curated metadata* (`metadata.json`, titles/authors/DOIs) is not.

> `ingestion/data/metadata.json` is gitignored and **not** backed up by code —
> keep a copy wherever the corpus is backed up.

---

## 3. Restore drill (mandatory)

A backup that has never been restored is not a backup.

1. Monthly: restore the latest Supabase backup (or a `pg_dump` export) to a fresh
   project/branch.
2. Apply `database/migrations/*` and re-run `ingestion/ingest.py --verify-only`.
3. Assert `/settings` responds and a known row count matches.
4. Record the result in the change log.

---

## 4. Recovery expectations

- **RPO**: daily (Supabase daily backup). **RTO**: within one working day.
- Two consecutive missed backups is an incident (SOP 003).
- Neon snapshots/PITR are **not** a substitute for an off-site copy; the Supabase
  project is the source of truth and a single project is a single point of failure
  until a staging/secondary Supabase exists.
