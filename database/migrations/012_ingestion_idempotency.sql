-- ============================================================================
-- Migration: 012_ingestion_idempotency.sql
-- Description: Make document entry idempotent and auditable now that ingestion
--   runs outside Modal (ingestion/ingest.py, CPU + bge-base-en-v1.5).
--
--   Before this migration the pipeline inserted a documents_catalog row before
--   its chunks. A failure mid-file left an orphan catalog row, and re-running a
--   directory created duplicate documents — the live corpus already contained
--   18 duplicated titles (e.g. "Asb Policy Brief Book" x7).
--
--   * documents_catalog.content_hash  — SHA-256 of the source file, the dedupe key
--   * documents_catalog.source_filename — original filename for traceability
--   * documents_catalog.ingested_at   — when the row was written
--   * document_embeddings.chunk_index — chunk order, useful for debugging excerpts
--   * ingestion_logs.document_id      — links a log line to the document it wrote
--
-- Run in the Supabase SQL Editor (project ihglhsqegpfkeajrbmgn) or with
-- `psql "$DATABASE_URL" -f 012_ingestion_idempotency.sql`.
-- Idempotent: safe to run more than once.
-- ============================================================================

ALTER TABLE public.documents_catalog
  ADD COLUMN IF NOT EXISTS content_hash text,
  ADD COLUMN IF NOT EXISTS source_filename text,
  ADD COLUMN IF NOT EXISTS ingested_at timestamptz NOT NULL DEFAULT now();

-- One document per unique file content. Partial so pre-existing NULLs are fine.
CREATE UNIQUE INDEX IF NOT EXISTS documents_catalog_content_hash_key
  ON public.documents_catalog (content_hash)
  WHERE content_hash IS NOT NULL;

-- Supports the CLI's per-file hash lookup.
CREATE INDEX IF NOT EXISTS documents_catalog_hash_lookup
  ON public.documents_catalog (content_hash, id)
  WHERE content_hash IS NOT NULL;

ALTER TABLE public.document_embeddings
  ADD COLUMN IF NOT EXISTS chunk_index integer;

ALTER TABLE public.ingestion_logs
  ADD COLUMN IF NOT EXISTS document_id uuid
  REFERENCES public.documents_catalog (id) ON DELETE SET NULL;

-- Deny-by-default posture is unchanged: RLS stays enabled with no policies.
-- Only the backend's service_role key (which bypasses RLS) may read/write.
ALTER TABLE public.documents_catalog    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_embeddings  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ingestion_logs       ENABLE ROW LEVEL SECURITY;

ANALYZE public.documents_catalog;
