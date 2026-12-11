# Data Ingestion (Document Entry)

[← Back to README](../README.md)

How new publications get into acAIcia's Supabase corpus, how their metadata drives
citations, and what to do when a file refuses to ingest.

> **Status (2026-12):** the Modal GPU pipeline (`ingestion/app.py`) is **legacy and
> disabled** — the `ciforicraf-ai` Modal workspace exceeded its spend limit. The
> supported path is the CPU CLI `ingestion/ingest.py`, which writes the same
> 768-dim `BAAI/bge-base-en-v1.5` vectors the query backend uses at retrieval
> time. Nothing about the running query service depends on Modal.
>
> **Mistral enrichment (opt-in, `--ocr` / `--autometadata`):** the CLI can also
> use the Mistral API to OCR scanned PDFs and auto-extract citation metadata.
> Both are optional and disabled by default — without a `MISTRAL_API_KEY` the CLI
> behaves exactly as before. See [§9 Mistral enrichment](#9-mistral-enrichment-ocr--metadata).

---

## 1. Why the embedding model is not negotiable

Retrieval compares the user's query vector against stored chunk vectors with
cosine distance (`match_documents_hybrid`, `match_documents`), so **the ingestion
embedder and the query embedder must be the same model, same version, same
dimension.**

| Layer | Model | Dimension | Where |
|---|---|---|---|
| Corpus (chunks) | `BAAI/bge-base-en-v1.5` | 768 | `document_embeddings.embedding vector(768)` |
| Query backend | `BAAI/bge-base-en-v1.5` | 768 | baked into `backend/Dockerfile`, `backend/core.py` |
| Semantic cache | same model | 768 | `semantic_cache.query_embedding` |

Mistral is the **generation** provider (Guardian/Architect/Synthesis) and now the
optional **document-enrichment** provider (OCR + metadata extraction, §10).
Mistral's `mistral-embed` is 1024-dim and is *not* used here: switching to it would
require re-embedding all ~21k chunks plus the cache and every `vector(768)` column,
and would invalidate the current corpus until that re-embed finished.

---

## 2. Architecture

```mermaid
flowchart LR
    A["PDF / DOCX / PPTX / MD / TXT"] --> B["ingestion/ingest.py (local CPU)"]
    M["metadata.json"] --> B
    B --> C["PyMuPDF / python-docx / python-pptx"]
    C --> D["RecursiveCharacterTextSplitter<br/>2500 chars, 250 overlap"]
    D --> E["bge-base-en-v1.5<br/>768-dim vectors (CPU)"]
    E --> F[("Supabase<br/>documents_catalog")]
    E --> G[("Supabase<br/>document_embeddings")]
    B --> H[("Supabase<br/>ingestion_logs")]
    B -. "scanned PDF only (--ocr)" .-> O["Mistral OCR<br/>mistral-ocr-latest"]
    B -. "no manual entry (--autometadata)" .-> N["Mistral metadata<br/>mistral-small-latest"]
    O --> D
```

Ingestion runs on the operator's machine (or any CPU box), not on Railway and
not on Modal. The only required network dependency is the Supabase REST
endpoint; Mistral OCR/metadata are opt-in (see §10).

---

## 3. Prerequisites

```bash
# 1. Dependencies (Python 3.11/3.12; CPU torch keeps this ~200 MB)
python -m venv .venv-ingest
. .venv-ingest/bin/activate
pip install -r ingestion/requirements-ingest.txt
# or, with uv:
# uv venv --python 3.12 .venv-ingest && uv pip install -r ingestion/requirements-ingest.txt
```

Credentials come from `backend/.env` by default (`SUPABASE_URL`, `SUPABASE_KEY`)
or from the process environment. `SUPABASE_KEY` must be the **service-role** key:
row-level security is deny-by-default for `anon`/`authenticated`, so an anon key
will fail every write.

```bash
# 2. Read-only readiness check: DB, model, retrieval RPC
python ingestion/ingest.py --verify-only
```

Expected output when healthy:

```
acAIcia ingestion readiness:
  database reachable: 452 documents / 21119 chunks
  idempotency: content_hash column present
  embedding model: BAAI/bge-base-en-v1.5 → 768 dims
  hybrid retrieval RPC: ok (1 row(s))
```

If it reports `migration 012 not applied`, run
`database/migrations/012_ingestion_idempotency.sql` before the first batch —
without it the CLI still works but falls back to title+DOI dedupe, which cannot
catch the same file ingested under a different title.

---

## 4. Adding documents

```bash
mkdir -p ingestion/data
cp ~/Downloads/new-report.pdf ingestion/data/
# optional but strongly recommended: add a metadata entry (section 5)

# inspect without writing (parses, sanitizes, chunks, validates metadata)
python ingestion/ingest.py ingestion/data/new-report.pdf --dry-run

# ingest
python ingestion/ingest.py ingestion/data/new-report.pdf

# whole folder at once
python ingestion/ingest.py ingestion/data
```

Useful flags:

| Flag | Purpose |
|---|---|
| `--dry-run` | parse + chunk + metadata report, no model load, no DB writes |
| `--force` | delete the existing document (cascade) and re-ingest it |
| `--limit N` | stop after N files |
| `--metadata PATH` | alternate metadata file |
| `--env-file PATH` | alternate dotenv file |
| `--ocr` | OCR scanned PDFs via Mistral OCR when text extraction finds too little text (§10) |
| `--autometadata` | auto-extract title/authors/year/DOI via Mistral for files without a `metadata.json` entry (§10) |
| `-v` | debug logging |

### What a run does, in order

1. Reads the file and computes a SHA-256 of its bytes.
2. Skips it if that hash (or, pre-migration, the title+DOI) is already in
   `documents_catalog` — unless `--force`. This check runs **before** any
   parsing/OCR/embedding, so a re-run never re-OCRs or re-embeds a file it has
   already ingested.
3. Extracts text, then **sanitizes** it: lone UTF-16 surrogates become `�`,
   control characters are dropped, whitespace is collapsed. This is the fix for
   the Modal-era `unsupported Unicode escape` failures (`dyaf169.pdf`,
   `ffgc-04-755104.pdf`), which lost those documents entirely.
4. Rejects files with fewer than 200 extractable characters — that is almost
   always a scanned PDF that needs OCR. With `--ocr`, a short PDF is routed
   through Mistral OCR instead of being rejected (§10).
5. With `--autometadata`, extracts citation metadata for files with no manual
   `metadata.json` entry (§10). A manual entry always wins.
6. Chunks with the original parameters (2500 / 250) so new chunks match the
   existing corpus distribution.
7. Embeds **before** touching the database, then inserts the catalog row, then
   chunks in batches of 50. If a chunk batch fails, the catalog row is deleted so
   no orphan document is left behind.
8. Writes one `ingestion_logs` row (`Success` / `Failed` + error message).

Re-running the same command is safe: already-ingested files are reported as
`skipped`, and a crash mid-file leaves no half-document.

### Known limitation: chunk tails exceed the model window

`bge-base-en-v1.5` has a 512-token maximum sequence length, while a 2500-character
chunk is roughly 550–650 tokens for English prose. `SentenceTransformer.encode`
**truncates silently**, so the last ~10–20% of a long chunk contributes nothing to
its vector (it is still stored in `chunk_text` and still reaches the synthesis
prompt). This pre-dates the CLI and was kept unchanged on purpose: changing the
chunk length now would make new chunks incomparable with the existing 21k vectors.
It is a real recall edge case — if precision on long, dense paragraphs becomes a
priority, handle it as a corpus-wide re-chunking project (see BACKLOG issue #9),
not as a local tweak.

---

## 5. Metadata: what makes citations correct

Chunk text alone is not enough — the synthesis agent builds citation tags from
`documents_catalog` (`authors`, `publication_year`, `doi`, `url_link`). Missing
metadata degrades answer quality directly:

| Missing field | Effect in generated answers |
|---|---|
| `authors` | citation falls back to a truncated title, e.g. `[Global Forest Status..., 2023]` |
| `publication_year` | citation renders as `[Author, n.d.]` |
| `doi` **and** `url_link` | source card has no outbound link |

`ingestion/data/metadata.json` is a JSON object keyed by **filename** (with
extension; stem and case-insensitive matches also work). Empty or malformed
metadata is the single most common cause of poor citations — the CLI warns per
file when a field is missing.

```json
{
  "new-report.pdf": {
    "title": "Peat Hydrological Properties and Vulnerability to Subsidence",
    "authors": ["Kartiwa, B.", "Adi, S.H."],
    "publication_year": 2025,
    "topic_keywords": ["peatlands", "hydrology"],
    "doi": "10.1016/j.ecolind.2025.112233",
    "url_link": "https://doi.org/10.1016/j.ecolind.2025.112233"
  }
}
```

Rules the CLI applies:

- `authors` must be a JSON array. A bare string is treated as one author and
  **never split on commas** (`"Kartiwa, B."` is one person, not two).
- `publication_year` is parsed from the first four digits and rejected outside
  1800–2100 (`"n.d."` → `null`).
- `doi` is normalized (strips `https://doi.org/`, `doi:` prefixes) and
  `url_link` defaults to `https://doi.org/<doi>`.
- `title` defaults to the filename with separators replaced and title-cased —
  acceptable for retrieval, bad for citations.

A copy-ready template lives at `ingestion/metadata.example.json`.
`ingestion/data/` is gitignored, so metadata is **not version-controlled** —
keep a copy wherever the corpus is backed up.

---

## 6. Idempotency & the live-corpus cleanup

Migration `012_ingestion_idempotency.sql` adds:

| Column | Table | Purpose |
|---|---|---|
| `content_hash` (unique, partial) | `documents_catalog` | one document per unique file |
| `source_filename` | `documents_catalog` | trace a row back to its file |
| `ingested_at` | `documents_catalog` | when it was written |
| `chunk_index` | `document_embeddings` | chunk order for debugging |
| `document_id` | `ingestion_logs` | join a log line to its document |

The corpus predates this migration and contains duplicates created by repeated
Modal runs — 18 titles appear more than once (e.g. `Asb Policy Brief Book` ×7,
`Dyaf169` ×6, `Ffgc-04-755104` ×6). They are harmless for retrieval (different
chunks from the same paper just compete with each other) but they inflate the
corpus and confuse source cards. Clean them deliberately, newest-first, after
reviewing what each duplicate contains:

```sql
-- inspect before deleting
SELECT title, count(*) AS copies, array_agg(id) AS ids
FROM documents_catalog GROUP BY title HAVING count(*) > 1 ORDER BY copies DESC;
```

There is no automated de-duplication of existing rows; do it with your eyes open
and only for titles that are genuinely the same work.

---

## 7. Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `only N characters extracted … needs OCR` | scanned/image-only PDF | re-run with `--ocr` (§10), or OCR first (e.g. `ocrmypdf`) and re-ingest the OCR'd file |
| `unsupported Unicode escape` | broken PDF fonts emitting surrogates | automatic in the CLI (`sanitize_text`); only legacy Modal runs still fail |
| `embedding dimension 1024 != 768` | wrong model (e.g. `mistral-embed`) | unsupported; use `bge-base-en-v1.5` |
| `SUPABASE_URL and SUPABASE_KEY must be set` | no `backend/.env`, no env vars | pass `--env-file` or export the variables |
| writes fail with `permission denied` / RLS | anon key used instead of service-role | use the service-role key |
| `insert rejected` then document missing | chunk batch failed and was rolled back | check `ingestion_logs.error_message`, fix the file, re-run |
| ingestion works but answers never cite the doc | metadata missing authors/year | populate `metadata.json` (or use `--autometadata`), re-run with `--force` |
| `MISTRAL_API_KEY not set — OCR/autometadata disabled` | `--ocr`/`--autometadata` passed without a key | add `MISTRAL_API_KEY` to `backend/.env` or export it (§10) |

---

## 8. Verification

```bash
# readiness (read-only)
python ingestion/ingest.py --verify-only

# what the last runs did
#   select timestamp, filename, chunks_created, status, error_message
#   from ingestion_logs order by timestamp desc limit 20;

# embedding compatibility with the live corpus (read-only)
python - <<'PY'
import os
from dotenv import load_dotenv; load_dotenv("backend/.env")
from supabase import create_client
from sentence_transformers import SentenceTransformer
sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
v = SentenceTransformer("BAAI/bge-base-en-v1.5").encode(["peatland subsidence"], convert_to_numpy=True)[0]
print(sb.rpc("match_documents", {"query_embedding": v.tolist(), "match_threshold": 0.3, "match_count": 3}).execute().data)
PY
```

A healthy similarity for an on-topic query is roughly **0.70–0.80**. Similarities
clustered near 0.0–0.1 mean the vectors were produced by a different model —
stop and investigate before adding more documents.

Tests for the CLI (no network, no model):

```bash
python -m pytest tests/test_ingestion_cli.py -q
```

---

## 9. Mistral enrichment (OCR + metadata)

Two opt-in flags offload the two manual/broken steps of data entry to the Mistral
API, using the same `MISTRAL_API_KEY` the query backend uses for generation. Both
default **off** — the CLI is unchanged without them.

```bash
# OCR a folder of scanned PDFs AND auto-extract citation metadata
python ingestion/ingest.py ingestion/data --ocr --autometadata

# review what OCR + metadata extraction would produce before writing anything
python ingestion/ingest.py ingestion/data --ocr --autometadata --dry-run
```

### What each flag does

| Flag | Model | When it runs | Failure behaviour |
|---|---|---|---|
| `--ocr` | `mistral-ocr-latest` | a `.pdf` extracts fewer than 200 characters | falls back to the normal "needs OCR" rejection |
| `--autometadata` | `mistral-small-latest` | the file has **no** entry in `metadata.json` | falls back to filename-derived metadata + warnings |

- **OCR** base64-encodes the PDF and calls the Mistral OCR endpoint, joining the
  returned per-page markdown into the normal chunk pipeline. Scanned PDFs that
  previously failed now ingest. OCR output still passes through `sanitize_text`.
- **Metadata** feeds the first ~4,000 characters (title page + abstract) to a
  JSON-schema-constrained call (`client.chat.parse`) and maps the result through
  the *same* `resolve_metadata` validation as a manual entry — comma-safe author
  names, year range 1800–2100, DOI normalisation. **A manual `metadata.json`
  entry always wins** over auto-extraction, so the model can never clobber a
  value an operator already curated.

### Cost & credentials

- OCR is ~$1 per 1,000 pages; metadata is one small completion per file (a
  fraction of a cent at Mistral's input rate). For a corpus of hundreds of
  documents this is dollars, not tens of dollars.
- `MISTRAL_API_KEY` is read from `backend/.env` (the `--env-file` default) or the
  process environment. It must exist on the operator machine — it is **not**
  shipped in the repo and is not needed by Railway ingestion (there is none).
- Re-running a folder is safe: the content-hash skip runs *before* OCR/metadata,
  so already-ingested files never re-OCR or re-extract.

---

## 10. Legacy Modal pipeline (rollback only)

`ingestion/app.py` still describes the original GPU path: `upload.py` syncs files
to the Modal Volume `acaicia-data-volume`, `process_documents` runs on a T4,
embeds with the same model, and writes the same tables. It cannot run while the
`ciforicraf-ai` workspace is disabled, and `upload.py` shells out to a `modal`
CLI that is not installed in this environment. Treat it as documentation of the
old flow, not an operational path.

If Modal is ever re-enabled, do **not** run it against a corpus that already
contains the same files — it has no hash-based dedupe and will duplicate them
again. Prefer `ingestion/ingest.py` regardless of GPU availability; CPU
throughput is adequate (a 449-chunk report embeds in well under a minute) and it
avoids a second code path.
