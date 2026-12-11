# ADR 0018: Mistral-Enriched Data Entry (OCR + Metadata)

- **Status**: Accepted & Implemented
- **Date**: 2026-12-10
- **Deciders**: Landscape Alliance Engineering Team
- **Related**: ADR 0017 (Modal-free CPU ingestion), ADR 0009 (Modal → Railway backend), ADR 0016 (citation quality)

---

## 1. Context & Problem Statement

ADR 0017 shipped `ingestion/ingest.py` — a Modal-free CPU CLI that writes the same
768-dim `BAAI/bge-base-en-v1.5` representation as the query backend. It restored
data entry after the Modal workspace was disabled, but left two data-entry gaps
that degrade answer quality:

1. **Scanned/image PDFs are rejected.** When PyMuPDF extracts fewer than 200
   characters, the CLI raises a "needs OCR" error and the document never enters
   the corpus. OCR was left as a manual, out-of-band step (`ocrmypdf`).
2. **Metadata is manual and frequently absent.** Citation tags come from
   `documents_catalog` (`authors`, `publication_year`, `doi`). `metadata.json` is
   a hand-edited JSON file that is empty by default, so the single most common
   cause of poor citations is simply missing metadata. `docs/data_ingestion.md`
   calls this out explicitly: missing authors → title tags, missing year → `[n.d.]`,
   missing DOI/URL → no source link.

Both gaps are "understanding" problems, not "representation" problems, and both
are exactly the kind of task a frontier LLM + document model handle well.

## 2. Decision

Add two **opt-in** Mistral enrichments to the existing CPU CLI, both default-off
and both degrading gracefully when `MISTRAL_API_KEY` is absent:

- **`--ocr`** routes a PDF that extracts fewer than 200 characters through
  Mistral OCR (`mistral-ocr-latest`), joining the returned per-page markdown into
  the normal chunk pipeline. Non-PDF files are not OCR'd.
- **`--autometadata`** extracts `title` / `authors` / `publication_year` / `doi` /
  `topic_keywords` / `url_link` from the first ~4,000 characters using
  `mistral-small-latest` with a JSON-schema-constrained call
  (`client.chat.parse`), then maps the result through the **existing**
  `resolve_metadata` validation (comma-safe authors, year range 1800–2100, DOI
  normalisation).

Guardrails:

- **A manual `metadata.json` entry always wins** over auto-extraction. The model
  can fill gaps, never clobber curated values.
- **Idempotency runs first.** The content-hash skip was moved *before* text
  extraction/OCR/metadata, so re-running a folder never re-OCRs or re-extracts an
  already-ingested file — and never spends Mistral calls on a skip.
- **The embedder is unchanged.** OCR and metadata extraction do not touch the
  embedding model; `mistral-embed` (1024-dim) remains out of scope, so the corpus
  and query path stay on `bge-base-en-v1.5` (768-dim) with zero re-embedding.
- **No new runtime surface.** Enrichment lives only in the operator-run CLI, not
  on Railway, so no service-role writes or upload limits are exposed over HTTP
  (same rationale as ADR 0017's rejected "Railway admin endpoint" alternative).

## 3. Consequences

**Positive**

- Scanned PDFs enter the corpus instead of being rejected.
- Citation metadata is produced automatically and consistently, directly
  addressing the leading cause of degraded citations.
- Enrichment is opt-in and cost-bounded: OCR ≈ $1/1,000 pages, metadata ≈ a
  fraction of a cent per file. For hundreds of documents this is dollars.

**Negative / trade-offs**

- Adds a `mistralai` (>=3.0) + `pydantic` dependency to the ingestion venv
  (`ingestion/requirements-ingest.txt`). Imports are lazy, so `ingest.py` still
  imports without them.
- Auto-extracted metadata can be wrong (misread author names, guessed years). It
  is mitigated by `--dry-run` review, warnings on missing fields, and manual
  precedence — but a human should still spot-check before large batches.
- `MISTRAL_API_KEY` must now exist on the operator machine (in `backend/.env` or
  the process env) for enrichment; it is not committed and is not exposed to the
  browser.

## 4. Alternatives considered

| Alternative | Why rejected |
|---|---|
| Re-enable the Modal GPU ingestion path | Spend-limit risk, no dedupe, second code path (ADR 0017) |
| Local OCR only (`ocrmypdf`/Tesseract) | Lower OCR quality on complex/table documents; metadata extraction still unsolved |
| Auto-metadata on the query backend at answer time | Duplicate per-query cost and non-determinism; metadata belongs at ingestion |
| Switch ingestion to `mistral-embed` | 1024-dim mismatch; requires full corpus + cache re-embed with no quality gain established |
| Expose ingestion over HTTP on Railway | Service-role writes + public surface = corpus-poisoning risk (ADR 0017) |

## 5. Verification

- `python -m pytest tests/test_ingestion_cli.py -q` → 27 tests, including new
  coverage for `ocr_pdf_text` (correct model/data-URL + page join),
  `extract_metadata_via_llm` (resolve-ready dict + `None` on empty), OCR trigger
  + graceful disable, autometadata fill + manual precedence, and the
  skip-before-Mistral guarantee.
- `python ingestion/ingest.py --verify-only` reports `mistral enrichment: key
  present, SDK ok (N model(s) visible)` when `MISTRAL_API_KEY` is set.
- Without a key, `--ocr`/`--autometadata` log a warning and the CLI proceeds with
  the exact pre-ADR-0018 behaviour.
