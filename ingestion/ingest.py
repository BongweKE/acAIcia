#!/usr/bin/env python3
"""CPU ingestion CLI for acAIcia — Modal-free document entry.

This is the supported way to add documents to the Supabase corpus now that the
legacy Modal workspace (``ingestion/app.py``) is disabled. It produces exactly
the same representation as the Modal pipeline — 2500/250-character chunks and
768-dim ``BAAI/bge-base-en-v1.5`` vectors — so new documents are comparable with
the existing 21k-chunk corpus and with query-time embeddings.

Usage (from the repository root):

    # read-only health check: env, model, DB, retrieval RPC
    python ingestion/ingest.py --verify-only

    # parse/chunk/metadata check, no model, no writes
    python ingestion/ingest.py ingestion/data/*.pdf --dry-run

    # real ingestion
    python ingestion/ingest.py ingestion/data/*.pdf

    # re-ingest a file even if its hash is already present
    python ingestion/ingest.py path/to/report.pdf --force

    # OCR scanned PDFs and auto-extract citation metadata via Mistral (opt-in)
    python ingestion/ingest.py ingestion/data --ocr --autometadata

Credentials are read from ``backend/.env`` by default (``SUPABASE_URL``,
``SUPABASE_KEY``, and optionally ``MISTRAL_API_KEY`` for ``--ocr`` /
``--autometadata``) or from the process environment. The Supabase key must be
the service_role key: RLS is deny-by-default for anon/authenticated.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

LOG = logging.getLogger("acaicia.ingest")

SUPPORTED_EXTENSIONS = (".pdf", ".md", ".txt", ".docx", ".pptx")
CHUNK_SIZE = 2500
CHUNK_OVERLAP = 250
EMBED_MODEL_NAME = "BAAI/bge-base-en-v1.5"
EMBED_DIM = 768
INSERT_BATCH_SIZE = 50
MIN_EXTRACTED_CHARS = 200  # below this a PDF is almost certainly a scan

# Mistral enrichment (opt-in). OCR rescues scanned/image PDFs that PyMuPDF can
# only read as empty; autometadata extracts citation fields from the opening
# text. Neither is required — without a MISTRAL_API_KEY the CLI behaves exactly
# as before (scanned PDFs are rejected, metadata comes from metadata.json).
OCR_MODEL_NAME = "mistral-ocr-latest"
METADATA_MODEL_NAME = "mistral-small-latest"
OCR_MEDIA_TYPES = {".pdf": "application/pdf"}
METADATA_PROMPT_CHARS = 4000


# ─────────────────────────────────────────────────────────────────────────────
# Text handling
# ─────────────────────────────────────────────────────────────────────────────
_SURROGATES = re.compile(r"[\ud800-\udfff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(text: str) -> str:
    """Make extracted text safe for PostgREST JSON and for pgvector storage.

    PyMuPDF can emit lone UTF-16 surrogates (common in CID-encoded or broken
    PDFs). PostgREST rejects those with ``unsupported Unicode escape``, which is
    exactly how ``ffgc-04-755104.pdf`` and ``dyaf169.pdf`` failed on the Modal
    pipeline. Replace them, drop control characters, and collapse runaway
    whitespace while keeping paragraph breaks.
    """
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SURROGATES.sub("\ufffd", text)
    text = _CONTROL.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str) -> list[str]:
    """Split text with the same splitter/parameters the Modal pipeline used."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        length_function=len,
    )
    return splitter.split_text(text)


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# Parsing
# ─────────────────────────────────────────────────────────────────────────────
def extract_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            import pymupdf as fitz  # PyMuPDF >= 1.24
        except ImportError:  # pragma: no cover - older releases
            import fitz

        with fitz.open(path) as doc:
            return "".join(page.get_text() + "\n" for page in doc)
    if ext in (".md", ".txt"):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    if ext == ".docx":
        from docx import Document

        doc = Document(path)
        return "".join(p.text + "\n" for p in doc.paragraphs)
    if ext == ".pptx":
        from pptx import Presentation

        out: list[str] = []
        for slide in Presentation(path).slides:
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    out.append(shape.text + "\n")
        return "".join(out)
    raise ValueError(f"Unsupported file type: {ext}")


# ─────────────────────────────────────────────────────────────────────────────
# Metadata
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class DocMetadata:
    title: str
    authors: list[str] = field(default_factory=list)
    publication_year: Optional[int] = None
    topic_keywords: list[str] = field(default_factory=list)
    url_link: Optional[str] = None
    doi: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value).strip()]


def _as_year(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        year = int(str(value).strip()[:4])
    except (TypeError, ValueError):
        return None
    return year if 1800 <= year <= 2100 else None


def _normalize_doi(value: Any) -> Optional[str]:
    if not value:
        return None
    doi = str(value).strip()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.I)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    return doi or None


def load_metadata(path: Optional[str]) -> dict[str, dict]:
    if not path or not os.path.exists(path):
        if path:
            LOG.warning("Metadata file not found: %s", path)
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        # An empty or broken metadata.json must not abort a batch: documents still
        # ingest, they just lose authors/year/DOI (and therefore citation quality).
        LOG.warning(
            "Could not parse %s (%s) — continuing without catalog metadata; "
            "citations will fall back to title/year defaults",
            path,
            exc,
        )
        return {}
    if not isinstance(data, dict):
        LOG.warning("%s must contain a JSON object keyed by filename — ignoring", path)
        return {}
    return {str(k): (v if isinstance(v, dict) else {}) for k, v in data.items()}


def resolve_metadata(filename: str, raw: dict[str, Any]) -> DocMetadata:
    """Build catalog metadata from a metadata.json entry, with safe fallbacks."""
    stem = os.path.splitext(os.path.basename(filename))[0]
    default_title = stem.replace("_", " ").replace("-", " ").strip().title()
    warnings: list[str] = []

    title = (raw.get("title") or "").strip() or default_title
    authors = _as_list(raw.get("authors"))
    year = _as_year(raw.get("publication_year") or raw.get("year"))
    doi = _normalize_doi(raw.get("doi"))
    url = (raw.get("url_link") or raw.get("url") or "").strip() or None

    if not authors:
        warnings.append("missing authors → citations fall back to title tags")
    if year is None:
        warnings.append("missing publication_year → citations render as [n.d.]")
    if not doi and not url:
        warnings.append("no DOI and no URL → source card has no outbound link")
    if not url and doi:
        url = f"https://doi.org/{doi}"

    return DocMetadata(
        title=title,
        authors=authors,
        publication_year=year,
        topic_keywords=_as_list(raw.get("topic_keywords") or raw.get("keywords")),
        url_link=url,
        doi=doi,
        warnings=warnings,
    )


def metadata_for(filename: str, catalog: dict[str, dict]) -> DocMetadata:
    """Look up metadata by full filename, then by stem (case-insensitive)."""
    base = os.path.basename(filename)
    if base in catalog:
        return resolve_metadata(base, catalog[base])
    lowered = {k.lower(): v for k, v in catalog.items()}
    if base.lower() in lowered:
        return resolve_metadata(base, lowered[base.lower()])
    stem = os.path.splitext(base)[0]
    entry = next(
        (v for k, v in lowered.items() if os.path.splitext(k)[0] == stem.lower()), {}
    )
    return resolve_metadata(base, entry)


def _has_manual_entry(filename: str, catalog: dict[str, dict]) -> bool:
    """True if ``filename`` has an explicit (manual) metadata.json entry.

    Used so ``--autometadata`` only fills in gaps the operator did not already
    specify — a manual entry always wins over model extraction.
    """
    base = os.path.basename(filename)
    if base in catalog:
        return True
    lowered = {k.lower(): v for k, v in catalog.items()}
    if base.lower() in lowered:
        return True
    stem = os.path.splitext(base)[0]
    return any(os.path.splitext(k)[0] == stem.lower() for k in lowered)


# ─────────────────────────────────────────────────────────────────────────────
# Mistral enrichment (OCR + metadata) — opt-in, lazily imported
# ─────────────────────────────────────────────────────────────────────────────
def _load_env(env_file: Optional[str]) -> None:
    """Load a dotenv file (idempotent; never overrides existing env vars)."""
    if not env_file or not os.path.exists(env_file):
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(env_file, override=False)


def get_mistral_client():
    """Return a configured Mistral client, or None if the key is not set.

    The import is lazy so ``ingest.py`` imports cleanly without ``mistralai``
    installed; the enrichment paths are opt-in flags.
    """
    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        return None
    try:
        from mistralai.client import Mistral
    except ImportError:  # pragma: no cover - older SDK layout
        from mistralai import Mistral
    return Mistral(api_key=api_key)


def ocr_pdf_text(path: str, client) -> str:
    """OCR a scanned PDF via Mistral OCR; return the joined markdown text."""
    import base64

    with open(path, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode("ascii")
    ext = os.path.splitext(path)[1].lower()
    media_type = OCR_MEDIA_TYPES.get(ext, "application/pdf")
    resp = client.ocr.process(
        model=OCR_MODEL_NAME,
        document={
            "type": "document_url",
            "document_url": f"data:{media_type};base64,{b64}",
        },
        include_image_base64=False,
    )
    pages = getattr(resp, "pages", None) or []
    return "\n".join(getattr(p, "markdown", "") or "" for p in pages)


def extract_metadata_via_llm(text: str, client) -> Optional[dict]:
    """Extract catalog metadata from a document's opening text via Mistral.

    Returns a dict shaped for ``resolve_metadata`` (which re-applies all the
    existing validation: comma-safe authors, year range, DOI normalisation), or
    ``None`` on failure so callers fall back to the filename-derived metadata.
    """
    from pydantic import BaseModel, Field

    class ExtractedMeta(BaseModel):
        title: str
        authors: list[str] = Field(default_factory=list)
        publication_year: Optional[int] = None
        doi: Optional[str] = None
        topic_keywords: list[str] = Field(default_factory=list)
        url_link: Optional[str] = None

    prompt = (
        "Extract bibliographic metadata from the opening text of this academic "
        "or technical document for a research citation database.\n"
        "Return a JSON object with exactly these keys:\n"
        '  "title": full publication title (string)\n'
        '  "authors": list of author names as "Surname, Initials." strings\n'
        '  "publication_year": integer year, or null if not stated\n'
        '  "doi": DOI string, or null if none\n'
        '  "topic_keywords": list of 3-8 domain keywords\n'
        '  "url_link": canonical URL, or null if none\n'
        "Do not invent values that are not present in the text.\n\n"
        f"Document opening text:\n{text[:METADATA_PROMPT_CHARS]}"
    )
    resp = client.chat.parse(
        model=METADATA_MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        response_format=ExtractedMeta,
        temperature=0.0,
    )
    parsed = None
    choices = getattr(resp, "choices", None) or []
    if choices:
        message = getattr(choices[0], "message", None)
        if message is not None:
            parsed = getattr(message, "parsed", None)
            if parsed is None:
                content = getattr(message, "content", None)
                if isinstance(content, str):
                    parsed = ExtractedMeta.model_validate_json(content)
    if parsed is None:
        return None
    return {
        "title": getattr(parsed, "title", "") or "",
        "authors": list(getattr(parsed, "authors", []) or []),
        "publication_year": getattr(parsed, "publication_year", None),
        "doi": getattr(parsed, "doi", None),
        "topic_keywords": list(getattr(parsed, "topic_keywords", []) or []),
        "url_link": getattr(parsed, "url_link", None),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Supabase helpers
# ─────────────────────────────────────────────────────────────────────────────
def build_supabase(env_file: Optional[str]):
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        load_dotenv = None

    if env_file and os.path.exists(env_file):
        if load_dotenv:
            load_dotenv(env_file, override=False)
    elif env_file:
        LOG.warning("Env file not found: %s (using process environment)", env_file)

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    if not url or not key:
        raise SystemExit(
            "SUPABASE_URL and SUPABASE_KEY must be set (or provided via --env-file)."
        )
    from supabase import create_client

    return create_client(url, key)


def table_columns(sb, table: str, probes: Iterable[str]) -> set[str]:
    """Detect optional columns once, so the CLI works before/after migration 012."""
    present: set[str] = set()
    for col in probes:
        try:
            sb.table(table).select(col).limit(1).execute()
            present.add(col)
        except Exception:
            pass
    return present


# ─────────────────────────────────────────────────────────────────────────────
# Ingestion
# ─────────────────────────────────────────────────────────────────────────────
def expand_paths(patterns: list[str]) -> list[str]:
    files: list[str] = []
    for pattern in patterns:
        matches = glob.glob(pattern)
        if not matches:
            LOG.warning("No files matched: %s", pattern)
        for m in matches:
            if os.path.isdir(m):
                for ext in SUPPORTED_EXTENSIONS:
                    files.extend(glob.glob(os.path.join(m, f"*{ext}")))
            elif m.lower().endswith(SUPPORTED_EXTENSIONS):
                files.append(m)
            else:
                LOG.warning("Skipping unsupported file: %s", m)
    return sorted(dict.fromkeys(files))


def ingest_file(
    path: str,
    sb,
    embed_model,
    catalog_meta: dict[str, dict],
    *,
    force: bool = False,
    dry_run: bool = False,
    has_hash_col: bool = True,
    has_chunk_index: bool = True,
    has_log_document_id: bool = True,
    mistral_client=None,
    ocr_enabled: bool = False,
    autometadata: bool = False,
) -> dict:
    filename = os.path.basename(path)
    started = time.time()

    with open(path, "rb") as fh:
        raw_bytes = fh.read()
    file_hash = content_hash(raw_bytes)

    meta = metadata_for(filename, catalog_meta)
    has_manual_meta = _has_manual_entry(filename, catalog_meta)

    # Idempotency FIRST (before any parse/OCR/LLM), so re-runs never re-parse or
    # re-OCR already-ingested files — and never spend Mistral calls on skips.
    existing_id = None
    if sb is not None and has_hash_col:
        found = (
            sb.table("documents_catalog")
            .select("id")
            .eq("content_hash", file_hash)
            .limit(1)
            .execute()
        )
        if found.data:
            existing_id = found.data[0]["id"]
    elif sb is not None:
        query = sb.table("documents_catalog").select("id").eq("title", meta.title)
        if meta.doi:
            query = query.eq("doi", meta.doi)
        found = query.limit(1).execute()
        if found.data:
            existing_id = found.data[0]["id"]

    if existing_id and not force:
        LOG.info("%s: already ingested (document %s) — skipping", filename, existing_id)
        return {
            "filename": filename,
            "status": "skipped",
            "document_id": existing_id,
            "chunks": 0,
        }
    if existing_id and force:
        LOG.info("%s: --force, replacing document %s", filename, existing_id)

    text = sanitize_text(extract_text(path))
    if len(text) < MIN_EXTRACTED_CHARS and ocr_enabled and mistral_client is not None:
        if os.path.splitext(path)[1].lower() in OCR_MEDIA_TYPES:
            LOG.info(
                "%s: only %d chars extracted — running Mistral OCR (%s)",
                filename,
                len(text),
                OCR_MODEL_NAME,
            )
            text = sanitize_text(ocr_pdf_text(path, mistral_client))
        else:
            LOG.info(
                "%s: only %d chars extracted and not a supported OCR type — skipping OCR",
                filename,
                len(text),
            )
    if len(text) < MIN_EXTRACTED_CHARS:
        raise ValueError(
            f"only {len(text)} characters extracted — the file is probably a "
            "scanned/image PDF that needs OCR before ingestion"
        )

    if autometadata and mistral_client is not None and not has_manual_meta:
        try:
            auto_raw = extract_metadata_via_llm(text, mistral_client)
            if auto_raw:
                meta = resolve_metadata(filename, auto_raw)
                LOG.info(
                    "%s: auto-extracted metadata via %s", filename, METADATA_MODEL_NAME
                )
        except Exception as exc:
            LOG.warning(
                "%s: auto-metadata extraction failed (%s) — using filename fallback",
                filename,
                exc,
            )

    for warning in meta.warnings:
        LOG.warning("%s: %s", filename, warning)

    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("no chunks produced")

    if dry_run:
        preview = {
            "filename": filename,
            "status": "dry_run",
            "chunks": len(chunks),
            "chars": len(text),
            "title": meta.title,
            "authors": meta.authors[:3],
            "publication_year": meta.publication_year,
            "doi": meta.doi,
            "url_link": meta.url_link,
            "would_replace": bool(existing_id),
        }
        LOG.info(
            "%s: dry run ok — %d chunks, %d chars", filename, len(chunks), len(text)
        )
        return preview

    # Embed before touching the database so a model failure cannot orphan rows.
    embeddings = embed_model.encode(
        chunks, convert_to_numpy=True, batch_size=32, show_progress_bar=False
    )
    if len(embeddings) != len(chunks):
        raise ValueError(
            f"embedding count {len(embeddings)} != chunk count {len(chunks)}"
        )
    if len(embeddings[0]) != EMBED_DIM:
        raise ValueError(
            f"embedding dimension {len(embeddings[0])} != {EMBED_DIM}; "
            "the corpus and query path both require bge-base-en-v1.5"
        )

    doc_row: dict[str, Any] = {
        "title": meta.title,
        "authors": meta.authors,
        "publication_year": meta.publication_year,
        "topic_keywords": meta.topic_keywords,
        "url_link": meta.url_link,
        "doi": meta.doi,
    }
    if has_hash_col:
        doc_row["content_hash"] = file_hash
        doc_row["source_filename"] = filename

    if existing_id and force:
        sb.table("documents_catalog").delete().eq("id", existing_id).execute()

    inserted = sb.table("documents_catalog").insert(doc_row).execute()
    doc_id = inserted.data[0]["id"]
    LOG.info("%s: catalog row %s (%d chunks)", filename, doc_id, len(chunks))

    try:
        records = []
        for i, chunk in enumerate(chunks):
            vector = embeddings[i]
            vector = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            row = {
                "document_id": doc_id,
                "chunk_text": chunk,
                "embedding": vector,
            }
            if has_chunk_index:
                row["chunk_index"] = i
            records.append(row)
        for start in range(0, len(records), INSERT_BATCH_SIZE):
            sb.table("document_embeddings").insert(
                records[start : start + INSERT_BATCH_SIZE]
            ).execute()
    except Exception:
        # Roll back the catalog row; FK cascade removes any partially written chunks.
        try:
            sb.table("documents_catalog").delete().eq("id", doc_id).execute()
        except Exception:
            LOG.error("%s: could not roll back partial document %s", filename, doc_id)
        raise

    log_row: dict[str, Any] = {
        "filename": filename,
        "chunks_created": len(chunks),
        "status": "Success",
        "error_message": None,
    }
    if has_log_document_id:
        log_row["document_id"] = doc_id
    sb.table("ingestion_logs").insert(log_row).execute()

    LOG.info("%s: done in %.1fs", filename, time.time() - started)
    return {
        "filename": filename,
        "status": "success",
        "document_id": doc_id,
        "chunks": len(chunks),
        "replaced": bool(existing_id),
    }


def log_failure(sb, filename: str, error: str, has_log_document_id: bool) -> None:
    if sb is None:
        return
    row: dict[str, Any] = {
        "filename": filename,
        "chunks_created": 0,
        "status": "Failed",
        "error_message": str(error)[:2000],
    }
    if has_log_document_id:
        row["document_id"] = None
    try:
        sb.table("ingestion_logs").insert(row).execute()
    except Exception:
        try:
            row.pop("document_id", None)
            sb.table("ingestion_logs").insert(row).execute()
        except Exception as exc:  # pragma: no cover
            LOG.error("could not write ingestion_logs row: %s", exc)


def verify(sb, load_model: bool) -> int:
    """Read-only readiness check for the whole data-entry path."""
    ok = True
    try:
        docs = (
            sb.table("documents_catalog").select("id", count="exact").limit(1).execute()
        )
        chunks = (
            sb.table("document_embeddings")
            .select("id", count="exact")
            .limit(1)
            .execute()
        )
        print(f"  database reachable: {docs.count} documents / {chunks.count} chunks")
    except Exception as exc:
        print(f"  database: FAILED — {exc}")
        return 1

    cols = table_columns(sb, "documents_catalog", ["content_hash", "source_filename"])
    if "content_hash" in cols:
        print("  idempotency: content_hash column present")
    else:
        ok = False
        print(
            "  idempotency: migration 012 not applied (no content_hash) — will fall back to title/doi dedupe"
        )

    if load_model:
        try:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(EMBED_MODEL_NAME, local_files_only=True)
            vec = model.encode(["retrieval readiness probe"], convert_to_numpy=True)[0]
            print(f"  embedding model: {EMBED_MODEL_NAME} → {len(vec)} dims")
            if len(vec) != EMBED_DIM:
                ok = False
                print(f"  embedding dim mismatch: expected {EMBED_DIM}")
            res = sb.rpc(
                "match_documents_hybrid",
                {
                    "query_text": "retrieval readiness probe",
                    "query_embedding": vec.tolist(),
                    "match_count": 1,
                    "rrf_k": 60,
                },
            ).execute()
            print(f"  hybrid retrieval RPC: ok ({len(res.data)} row(s))")
        except Exception as exc:
            ok = False
            print(f"  embedding/retrieval: FAILED — {exc}")

    # Mistral enrichment readiness (opt-in; absence is not a failure).
    key = os.environ.get("MISTRAL_API_KEY")
    if not key:
        print(
            "  mistral enrichment: MISTRAL_API_KEY not set (OCR/autometadata disabled)"
        )
    else:
        try:
            from mistralai.client import Mistral
        except ImportError:  # pragma: no cover - older SDK layout
            from mistralai import Mistral
        try:
            client = Mistral(api_key=key)
            models = client.models.list()
            print(
                "  mistral enrichment: key present, SDK ok "
                f"({len(getattr(models, 'data', []) or [])} model(s) visible)"
            )
        except Exception as exc:
            print(f"  mistral enrichment: key present but unreachable — {exc}")
    return 0 if ok else 1


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────
def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingest documents into Supabase with bge-base-en-v1.5 (no Modal)."
    )
    parser.add_argument("paths", nargs="*", help="files, directories, or globs")
    parser.add_argument(
        "--metadata",
        default=os.path.join(os.path.dirname(__file__), "data", "metadata.json"),
        help="metadata.json keyed by filename (default: ingestion/data/metadata.json)",
    )
    parser.add_argument(
        "--env-file",
        default=os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "backend", ".env"
        ),
        help="dotenv file for SUPABASE_URL/SUPABASE_KEY (default: backend/.env)",
    )
    parser.add_argument(
        "--force", action="store_true", help="re-ingest even if hash exists"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="parse, sanitize, chunk and resolve metadata without writing or loading the model",
    )
    parser.add_argument("--limit", type=int, default=0, help="stop after N files")
    parser.add_argument(
        "--verify-only", action="store_true", help="read-only readiness check"
    )
    parser.add_argument(
        "--ocr",
        action="store_true",
        help="OCR scanned PDFs via Mistral OCR when text extraction finds too little text",
    )
    parser.add_argument(
        "--autometadata",
        action="store_true",
        help="auto-extract title/authors/year/DOI via Mistral for files without a metadata.json entry",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    # Load the env file once so MISTRAL_API_KEY is available even in --dry-run
    # (build_supabase also loads it, but only on non-dry-run paths).
    _load_env(args.env_file)

    sb = (
        build_supabase(args.env_file)
        if (not args.dry_run or args.verify_only)
        else None
    )
    if sb is None and not args.dry_run:
        return 1

    mistral_client = None
    if args.ocr or args.autometadata:
        mistral_client = get_mistral_client()
        if mistral_client is None:
            LOG.warning(
                "MISTRAL_API_KEY not set — OCR/autometadata disabled for this run"
            )

    if args.verify_only:
        print("acAIcia ingestion readiness:")
        return verify(sb, load_model=not args.dry_run)

    if not args.paths:
        parser.error("no input paths given (or use --verify-only)")

    files = expand_paths(args.paths)
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("No supported files found.")
        return 1

    catalog_meta = load_metadata(args.metadata)
    print(f"Ingesting {len(files)} file(s) with {EMBED_MODEL_NAME}")

    has_hash_col = has_chunk_index = has_log_document_id = False
    embed_model = None
    if sb is not None:
        cols = table_columns(
            sb,
            "documents_catalog",
            ["content_hash", "source_filename"],
        )
        has_hash_col = "content_hash" in cols
        if not has_hash_col:
            LOG.warning(
                "documents_catalog.content_hash missing — apply "
                "database/migrations/012_ingestion_idempotency.sql for hash-based dedupe"
            )
        has_chunk_index = "chunk_index" in table_columns(
            sb, "document_embeddings", ["chunk_index"]
        )
        has_log_document_id = "document_id" in table_columns(
            sb, "ingestion_logs", ["document_id"]
        )
    if not args.dry_run:
        from sentence_transformers import SentenceTransformer

        LOG.info("Loading %s (CPU)...", EMBED_MODEL_NAME)
        embed_model = SentenceTransformer(EMBED_MODEL_NAME)

    results: list[dict] = []
    failures = 0
    for path in files:
        name = os.path.basename(path)
        try:
            results.append(
                ingest_file(
                    path,
                    sb,
                    embed_model,
                    catalog_meta,
                    force=args.force,
                    dry_run=args.dry_run,
                    has_hash_col=has_hash_col,
                    has_chunk_index=has_chunk_index,
                    has_log_document_id=has_log_document_id,
                    mistral_client=mistral_client,
                    ocr_enabled=args.ocr,
                    autometadata=args.autometadata,
                )
            )
        except Exception as exc:
            failures += 1
            LOG.error("%s: FAILED — %s", name, exc)
            log_failure(sb, name, str(exc), has_log_document_id)

    print("\nSummary")
    for r in results:
        print(
            f"  {r['status']:<9} {r['filename']}  chunks={r.get('chunks', 0)}"
            + (f"  id={r.get('document_id')}" if r.get("document_id") else "")
        )
    if failures:
        print(f"  {failures} file(s) failed — see ingestion_logs for details")
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
