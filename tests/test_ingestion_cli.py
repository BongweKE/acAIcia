"""Tests for the Modal-free ingestion CLI (``ingestion/ingest.py``).

These cover the pure text/metadata helpers and the database side-effects of
``ingest_file`` using an in-memory fake of the supabase client — no network, no
model download.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ingestion import ingest  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Text handling
# ─────────────────────────────────────────────────────────────────────────────
def test_sanitize_text_replaces_lone_surrogates():
    # PyMuPDF emits lone surrogates for broken CID fonts; PostgREST rejects them.
    dirty = "Peat\u2019s carbon \ud800 stock\x00 is high"
    clean = ingest.sanitize_text(dirty)
    assert "\ud800" not in clean
    assert "\x00" not in clean
    assert "carbon" in clean


def test_sanitize_text_preserves_paragraphs():
    text = "First paragraph.\n\n\n\nSecond paragraph."
    assert ingest.sanitize_text(text) == "First paragraph.\n\nSecond paragraph."


def test_chunk_text_respects_size_and_overlap():
    paragraph = "soil organic carbon " * 250  # ~5,000 chars
    chunks = ingest.chunk_text(paragraph)
    assert len(chunks) >= 2
    assert all(len(c) <= ingest.CHUNK_SIZE for c in chunks)


def test_content_hash_is_stable_and_content_sensitive():
    assert ingest.content_hash(b"abc") == ingest.content_hash(b"abc")
    assert ingest.content_hash(b"abc") != ingest.content_hash(b"abd")


# ─────────────────────────────────────────────────────────────────────────────
# Metadata resolution
# ─────────────────────────────────────────────────────────────────────────────
def test_resolve_metadata_uses_filename_title_fallback():
    meta = ingest.resolve_metadata("SoilHealth-Rasche-2025.pdf", {})
    assert meta.title == "Soilhealth Rasche 2025"
    assert meta.publication_year is None
    assert any("authors" in w for w in meta.warnings)
    assert any("publication_year" in w for w in meta.warnings)
    assert any("DOI" in w for w in meta.warnings)


def test_resolve_metadata_normalises_doi_and_derives_url():
    meta = ingest.resolve_metadata(
        "x.pdf",
        {
            "title": "Peatlands",
            "authors": ["Kartiwa, B.", "Adi, S.H."],
            "publication_year": "2025",
            "doi": "https://doi.org/10.1016/j.ecolind.2025.1",
        },
    )
    assert meta.doi == "10.1016/j.ecolind.2025.1"
    assert meta.url_link == "https://doi.org/10.1016/j.ecolind.2025.1"
    assert meta.publication_year == 2025
    assert meta.warnings == []


def test_resolve_metadata_rejects_implausible_year():
    assert ingest._as_year("n.d.") is None
    assert ingest._as_year("1200") is None
    assert ingest._as_year(2024) == 2024


def test_load_metadata_tolerates_empty_file(tmp_path):
    # ingestion/data/metadata.json is currently a 0-byte file; a batch must not abort.
    path = tmp_path / "metadata.json"
    path.write_text("", encoding="utf-8")
    assert ingest.load_metadata(str(path)) == {}


def test_load_metadata_tolerates_malformed_json(tmp_path):
    path = tmp_path / "metadata.json"
    path.write_text("{not json", encoding="utf-8")
    assert ingest.load_metadata(str(path)) == {}


def test_metadata_for_matches_stem_and_case():
    catalog = {
        "SoilHealth-Rasche-2025.pdf": {
            "title": "Soil Health",
            "authors": ["Rasche, F."],
        }
    }
    meta = ingest.metadata_for("/tmp/soilhealth-rasche-2025.PDF", catalog)
    assert meta.title == "Soil Health"
    assert meta.authors == ["Rasche, F."]


def test_as_list_does_not_split_author_names():
    # "Kartiwa, B." must stay one author; commas belong to the name format.
    assert ingest._as_list("Kartiwa, B.") == ["Kartiwa, B."]
    assert ingest._as_list(["A, B.", "C, D."]) == ["A, B.", "C, D."]


# ─────────────────────────────────────────────────────────────────────────────
# Fake supabase client
# ─────────────────────────────────────────────────────────────────────────────
class FakeTable:
    def __init__(self, sb, name):
        self.sb = sb
        self.name = name
        self._filters = {}
        self._select = None
        self._insert = None
        self._delete = False

    # query building
    def select(self, cols, count=None):
        self._select = cols
        return self

    def eq(self, col, value):
        self._filters[col] = value
        return self

    def limit(self, _n):
        return self

    def order(self, *_a, **_k):
        return self

    # writes
    def insert(self, payload):
        self.sb.calls.append(("insert", self.name, payload))
        if self.name in self.sb.fail_on_insert:
            raise RuntimeError("insert rejected")
        self._insert = payload
        return self

    def delete(self):
        self.sb.calls.append(("delete", self.name, dict(self._filters)))
        self._delete = True
        return self

    def execute(self):
        if self._delete:
            self.sb.calls.append(("execute_delete", self.name, dict(self._filters)))
            return FakeResult([])
        if self._insert is not None:
            return FakeResult([{"id": "doc-1"}])
        if self._select is not None:
            return FakeResult(self.sb.rows_for(self.name, self._filters))
        return FakeResult([])


class FakeResult:
    def __init__(self, data):
        self.data = data
        self.count = len(data)


class FakeSupabase:
    def __init__(self, existing=None, fail_on_insert=()):
        self.existing = existing or {}
        self.fail_on_insert = set(fail_on_insert)
        self.calls = []

    def table(self, name):
        return FakeTable(self, name)

    def rows_for(self, name, filters):
        return self.existing.get(name, [])

    def inserted(self, table):
        return [p for (op, t, p) in self.calls if op == "insert" and t == table]


class FakeModel:
    def __init__(self, dim=768):
        self.dim = dim
        self.encoded = []

    def encode(self, texts, **_kwargs):
        self.encoded.append(list(texts))
        return [[0.01] * self.dim for _ in texts]


def _write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


# ─────────────────────────────────────────────────────────────────────────────
# ingest_file behaviour
# ─────────────────────────────────────────────────────────────────────────────
def test_ingest_file_dry_run_reports_without_model_or_writes(tmp_path):
    path = _write(tmp_path, "report.md", "peat " * 400)
    sb = FakeSupabase()
    result = ingest.ingest_file(path, sb, None, {}, dry_run=True)
    assert result["status"] == "dry_run"
    assert result["chunks"] >= 1
    assert sb.calls == []


def test_ingest_file_rejects_scanned_pdf_text(tmp_path):
    path = _write(tmp_path, "scan.txt", "   \n\n  ")
    with pytest.raises(ValueError, match="scanned"):
        ingest.ingest_file(path, FakeSupabase(), None, {}, dry_run=True)


def test_ingest_file_skips_when_hash_already_present(tmp_path):
    path = _write(tmp_path, "known.md", "carbon " * 400)
    digest = ingest.content_hash(open(path, "rb").read())
    sb = FakeSupabase(
        existing={"documents_catalog": [{"id": "existing-doc", "content_hash": digest}]}
    )
    model = FakeModel()
    result = ingest.ingest_file(path, sb, model, {})
    assert result["status"] == "skipped"
    assert result["document_id"] == "existing-doc"
    assert model.encoded == []


def test_ingest_file_inserts_catalog_then_chunks_and_logs(tmp_path):
    path = _write(tmp_path, "report.md", "agroforestry " * 400)
    sb = FakeSupabase()
    model = FakeModel()
    result = ingest.ingest_file(
        path,
        sb,
        model,
        {
            "report.md": {
                "title": "Agroforestry Report",
                "authors": ["Mwangi, J."],
                "publication_year": 2024,
            }
        },
    )
    assert result["status"] == "success"
    assert result["chunks"] == len(model.encoded[0])

    catalog_rows = sb.inserted("documents_catalog")
    assert catalog_rows[0]["title"] == "Agroforestry Report"
    assert catalog_rows[0]["publication_year"] == 2024
    assert len(catalog_rows[0]["content_hash"]) == 64

    chunk_rows = sb.inserted("document_embeddings")
    assert chunk_rows and chunk_rows[0][0]["document_id"] == "doc-1"
    assert len(chunk_rows[0][0]["embedding"]) == 768

    logs = sb.inserted("ingestion_logs")
    assert logs[0]["status"] == "Success"


def test_ingest_file_rolls_back_catalog_row_when_chunks_fail(tmp_path):
    path = _write(tmp_path, "broken.md", "climate " * 400)
    sb = FakeSupabase(fail_on_insert={"document_embeddings"})
    with pytest.raises(RuntimeError, match="insert rejected"):
        ingest.ingest_file(path, sb, FakeModel(), {})
    deletes = [
        c for c in sb.calls if c[0] == "execute_delete" and c[1] == "documents_catalog"
    ]
    assert deletes, "expected the orphaned catalog row to be deleted"
    assert deletes[0][2] == {"id": "doc-1"}


def test_ingest_file_rejects_wrong_embedding_dimension(tmp_path):
    path = _write(tmp_path, "dim.md", "forest " * 400)
    with pytest.raises(ValueError, match="dimension"):
        ingest.ingest_file(path, FakeSupabase(), FakeModel(dim=1024), {})


def test_expand_paths_deduplicates_and_filters(tmp_path):
    _write(tmp_path, "a.md", "x")
    _write(tmp_path, "b.exe", "x")
    files = ingest.expand_paths([str(tmp_path), str(tmp_path / "a.md")])
    assert [os.path.basename(f) for f in files] == ["a.md"]


# ─────────────────────────────────────────────────────────────────────────────
# Mistral enrichment seams (opt-in OCR + autometadata)
# ─────────────────────────────────────────────────────────────────────────────
def test_has_manual_entry_matches_full_stem_and_case():
    catalog = {"Report.PDF": {"title": "x"}}
    assert ingest._has_manual_entry("report.pdf", catalog) is True
    assert ingest._has_manual_entry("report.PDF", catalog) is True
    assert ingest._has_manual_entry("other.pdf", catalog) is False


def test_ocr_pdf_text_joins_page_markdown(tmp_path):
    path = _write(tmp_path, "scan.pdf", "binary-ish content")

    class FakeOCR:
        def process(self, model, document, include_image_base64=False):
            assert model == ingest.OCR_MODEL_NAME
            assert document["type"] == "document_url"
            assert document["document_url"].startswith("data:application/pdf;base64,")
            assert include_image_base64 is False
            p1 = type("Page", (), {"markdown": "one"})()
            p2 = type("Page", (), {"markdown": "two"})()
            return type("Resp", (), {"pages": [p1, p2]})()

    client = type("Client", (), {"ocr": FakeOCR()})()
    assert ingest.ocr_pdf_text(path, client) == "one\ntwo"


def test_extract_metadata_via_llm_returns_resolve_ready_dict():
    parsed = type(
        "Parsed",
        (),
        {
            "title": "Peat Hydrology",
            "authors": ["Kartiwa, B.", "Adi, S.H."],
            "publication_year": 2025,
            "doi": "10.1016/j.ecolind.2025.1",
            "topic_keywords": ["peatlands"],
            "url_link": None,
        },
    )()
    msg = type("Message", (), {"parsed": parsed, "content": None})()
    resp = type("Resp", (), {"choices": [type("Choice", (), {"message": msg})()]})()

    class FakeChat:
        def parse(self, model, messages, response_format, temperature=0.0):
            assert model == ingest.METADATA_MODEL_NAME
            assert response_format.__name__ == "ExtractedMeta"
            assert temperature == 0.0
            return resp

    client = type("Client", (), {"chat": FakeChat()})()
    out = ingest.extract_metadata_via_llm("some document text", client)
    assert out["title"] == "Peat Hydrology"
    assert out["authors"] == ["Kartiwa, B.", "Adi, S.H."]
    assert out["publication_year"] == 2025

    # The raw dict must flow through the existing validation (DOI normalise/URL derive).
    meta = ingest.resolve_metadata("x.pdf", out)
    assert meta.doi == "10.1016/j.ecolind.2025.1"
    assert meta.url_link == "https://doi.org/10.1016/j.ecolind.2025.1"


def test_extract_metadata_via_llm_returns_none_when_no_parsed():
    resp = type("Resp", (), {"choices": []})()

    class FakeChat:
        def parse(self, *args, **kwargs):
            return resp

    client = type("Client", (), {"chat": FakeChat()})()
    assert ingest.extract_metadata_via_llm("x", client) is None


def test_ingest_file_ocrs_scanned_pdf_when_enabled(tmp_path, monkeypatch):
    path = _write(tmp_path, "scan.pdf", "not really a pdf")
    monkeypatch.setattr(ingest, "extract_text", lambda p: "")

    calls = {}

    class FakeOCR:
        def process(self, model, document, include_image_base64=False):
            calls["model"] = model
            calls["document"] = document
            page = type("Page", (), {"markdown": "recovered " * 100})()
            return type("Resp", (), {"pages": [page]})()

    client = type("Client", (), {"ocr": FakeOCR()})()
    result = ingest.ingest_file(
        path,
        FakeSupabase(),
        None,
        {},
        dry_run=True,
        mistral_client=client,
        ocr_enabled=True,
    )
    assert result["status"] == "dry_run"
    assert result["chars"] > ingest.MIN_EXTRACTED_CHARS
    assert calls["model"] == ingest.OCR_MODEL_NAME
    assert calls["document"]["document_url"].startswith("data:application/pdf;base64,")


def test_ingest_file_still_rejects_when_ocr_disabled(tmp_path, monkeypatch):
    path = _write(tmp_path, "scan.txt", "   \n\n  ")
    monkeypatch.setattr(ingest, "extract_text", lambda p: "")
    with pytest.raises(ValueError, match="scanned"):
        ingest.ingest_file(
            path,
            FakeSupabase(),
            None,
            {},
            dry_run=True,
            mistral_client=object(),
            ocr_enabled=False,
        )


def test_ingest_file_skip_does_not_call_mistral(tmp_path, monkeypatch):
    # A re-run must short-circuit on the content hash BEFORE spending any
    # Mistral OCR/metadata calls.
    path = _write(tmp_path, "known.pdf", "x")
    digest = ingest.content_hash(open(path, "rb").read())
    sb = FakeSupabase(
        existing={"documents_catalog": [{"id": "existing", "content_hash": digest}]}
    )
    monkeypatch.setattr(ingest, "extract_text", lambda p: "")

    calls = []

    class SpyOCR:
        def process(self, *args, **kwargs):
            calls.append("ocr")
            return type("Resp", (), {"pages": []})()

    class SpyChat:
        def parse(self, *args, **kwargs):
            calls.append("metadata")
            return type("Resp", (), {"choices": []})()

    client = type("Client", (), {"ocr": SpyOCR(), "chat": SpyChat()})()
    result = ingest.ingest_file(
        path, sb, None, {}, mistral_client=client, ocr_enabled=True, autometadata=True
    )
    assert result["status"] == "skipped"
    assert calls == []


def test_ingest_file_autometadata_fills_missing_metadata(tmp_path, monkeypatch):
    path = _write(tmp_path, "report.md", "agroforestry " * 400)
    monkeypatch.setattr(
        ingest,
        "extract_metadata_via_llm",
        lambda text, client: {
            "title": "Auto Title",
            "authors": ["Mwangi, J."],
            "publication_year": 2024,
            "doi": None,
            "topic_keywords": ["agroforestry"],
        },
    )
    sb = FakeSupabase()
    result = ingest.ingest_file(
        path, sb, FakeModel(), {}, mistral_client=object(), autometadata=True
    )
    assert result["status"] == "success"
    row = sb.inserted("documents_catalog")[0]
    assert row["title"] == "Auto Title"
    assert row["authors"] == ["Mwangi, J."]
    assert row["publication_year"] == 2024


def test_ingest_file_manual_metadata_wins_over_autometadata(tmp_path, monkeypatch):
    path = _write(tmp_path, "report.md", "agroforestry " * 400)

    def boom(text, client):
        raise AssertionError("autometadata must not run when a manual entry exists")

    monkeypatch.setattr(ingest, "extract_metadata_via_llm", boom)
    catalog = {
        "report.md": {
            "title": "Manual Title",
            "authors": ["A, B."],
            "publication_year": 2020,
        }
    }
    sb = FakeSupabase()
    result = ingest.ingest_file(
        path, sb, FakeModel(), catalog, mistral_client=object(), autometadata=True
    )
    assert result["status"] == "success"
    assert sb.inserted("documents_catalog")[0]["title"] == "Manual Title"
