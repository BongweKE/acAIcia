# ADR 0017: Modal-Free CPU Ingestion (Document Entry)

- **Status**: Accepted & Implemented
- **Date**: 2026-12-10
- **Deciders**: Landscape Alliance Engineering Team
- **Related**: ADR 0009 (Modal → Railway backend), ADR 0010 (RLS deny-by-default), ADR 0016 (citation quality)

---

## 1. Context & Problem Statement

Document ingestion — the only way to add publications to acAIcia — lived entirely on
Modal: `ingestion/upload.py` pushed files to the `acaicia-data-volume`, and
`ingestion/app.py` (`acaicia-ingestion`, T4 GPU) parsed, chunked, embedded with
`BAAI/bge-base-en-v1.5`, and wrote `documents_catalog` / `document_embeddings`.

When the `ciforicraf-ai` Modal workspace exceeded its $30/month Starter limit, Modal
disabled serving for every app in it (ADR 0009). The query backend escaped to Railway,
but ingestion did not: **no new documents could be added at all.** By December 2026
the environment could not even run the old path — `modal` was not installed in the
project environment, no `modal` CLI was on `PATH`, and the checked-in `.venv` was
unusable (a Python 3.14 interpreter with a `python3.12` site-packages tree, no `pip`).

Two further defects in the old path made data entry lossy even when it did run:

1. **No idempotency.** Re-running a folder duplicated documents. The live corpus
   contains 18 duplicated titles (`Asb Policy Brief Book` ×7, `Dyaf169` ×6,
   `Ffgc-04-755104` ×6, …) and the catalog row was inserted *before* its chunks, so
   a mid-file failure left an orphan document.
2. **Fragile text handling.** Lone UTF-16 surrogates from broken PDF fonts made
   PostgREST reject the insert (`unsupported Unicode escape`) — `dyaf169.pdf` and
   `ffgc-04-755104.pdf` were lost — while scanned PDFs failed with a bare
   `No text extracted`.

## 2. Decision

Ship `ingestion/ingest.py`, a CPU CLI that writes the **same representation** as the
Modal pipeline, and treat the Modal path as legacy.

* **Model unchanged:** `BAAI/bge-base-en-v1.5`, 768 dimensions, chunk size 2500 /
  overlap 250. Query-time retrieval and the semantic cache both use this model, so
  changing the ingestion embedder would silently break similarity until the whole
  corpus (21k chunks) and cache were re-embedded. Mistral remains the *generation*
  provider only; `mistral-embed` (1024-dim) is explicitly not used.
* **No cloud runtime:** runs on the operator's machine or any CPU host. The only
  network dependency is the Supabase REST endpoint with the service-role key.
* **Idempotent by content hash:** migration 012 adds a unique partial
  `documents_catalog.content_hash`, plus `source_filename`, `ingested_at`,
  `document_embeddings.chunk_index` and `ingestion_logs.document_id`.
* **Fail closed:** files are parsed, sanitized, chunked and embedded *before* any
  write; the catalog row is deleted if a chunk batch fails, so no orphan documents
  and no half-ingested files.
* **Explicit metadata contract:** `metadata.json` supplies authors/year/DOI, which
  drive citation tags. The CLI warns per file when a field is missing and never
  splits an author name on commas (`"Kartiwa, B."` is one author).
* **Actionable failures:** scanned PDFs are rejected with an OCR message instead of
  a bare extraction error; surrogates are replaced before they reach PostgREST.

## 3. Consequences

**Positive**

* Data entry works today with no Modal account, no GPU, and no spend-limit risk.
* Corpus representations are guaranteed compatible with the query backend — verified
  by embedding a probe query locally and calling `match_documents_hybrid` against the
  live corpus (768 dims, 0.70–0.80 similarity on an on-topic query).
* Re-runs are safe, so batch ingestion can be retried without polluting the corpus.
* Ingestion cost drops to $0 API spend; the retired `rich-document-ingestion` Modal
  app was ~$2.09/month.

**Negative / trade-offs**

* Embedding a large report takes seconds-to-minutes on CPU instead of sub-second on
  a T4. At the corpus's scale (hundreds of documents, not millions of chunks) this
  is irrelevant; if bulk backfills become routine, run the same CLI on any GPU host —
  no code change, since the model and parameters are fixed.
* Operator-run ingestion means the service-role key must exist on an operator
  machine (`backend/.env`). That is already true for admin work; it is not exposed to
  the browser or to Railway.
* Existing duplicates and metadata gaps are **not** repaired automatically. They are
  documented with inspection queries in `docs/data_ingestion.md` and must be cleaned
  deliberately.

## 4. Alternatives considered

| Alternative | Why rejected |
|---|---|
| Re-enable the Modal workspace | Costs money, still a single point of failure, and the old path lacks dedupe and surrogate handling |
| Move ingestion onto Railway as an admin endpoint | Exposes service-role writes to HTTP, adds upload limits/timeouts, and gives a public surface that could poison the corpus |
| Switch ingestion to `mistral-embed` (1024-dim) | Requires re-embedding the entire corpus, cache and every `vector(768)` column; invalidates retrieval until complete; no quality gain established |
| Server-side embedding via `pgvector`/Postgres extension | Not available on the current Supabase plan; model parity with the query path would still need management |

## 5. Verification

* `python ingestion/ingest.py --verify-only` → DB reachable, `content_hash` present
  (after 012), 768-dim model, `match_documents_hybrid` returns rows.
* A synthetic probe document was ingested end-to-end and ranked **#1** (0.754)
  against a peatland query, then deleted; catalog/chunk counts returned to
  452 documents / 21,119 chunks.
* `python -m pytest tests/test_ingestion_cli.py -q` → 18 tests, covering surrogate
  sanitization, metadata resolution/validation, empty/malformed metadata tolerance,
  hash skip, rollback on chunk-batch failure, dimension guard, and path expansion.
