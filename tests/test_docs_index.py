from cka.docs import load_documents
from cka.index import tokenize


def test_latest_version_is_current_and_old_one_superseded(kb):
    status = {(d.doc_id, d.version): d.status for d in kb.documents}
    assert status[("URL", "3.0")] == "current"
    assert status[("URL", "2.0")] == "superseded"


def test_chunks_carry_citation_metadata(kb):
    c = next(c for c in kb.chunks if c.chunk_id == "URL@3.0#2")
    assert c.section.startswith("§ 2.")
    assert "4 dni" in c.text
    assert "wersja 3.0" in c.citation_label() and "2026-01-01" in c.citation_label()


def test_superseded_versions_are_never_searchable(kb):
    for role in ("robotnik", "hr"):
        ids = {c.chunk_id for c in kb.index.roles[role].chunks}
        assert not any(i.startswith("URL@2.0") for i in ids)


def test_restricted_chunks_are_not_in_a_worker_index(kb):
    worker = {c.doc_id for c in kb.index.roles["robotnik"].chunks}
    hr = {c.doc_id for c in kb.index.roles["hr"].chunks}
    assert "TAR" not in worker and "TAR" in hr


def test_worker_search_never_returns_restricted_chunks(kb):
    for mode in ("bm25", "dense", "hybrid", "hybrid_rerank"):
        hits = kb.index.search("stawka godzinowa operator prasy G3 taryfikator", "robotnik", mode=mode, k=10)
        assert all("robotnik" in h.chunk.acl for h in hits)
    hits = kb.index.search("stawka godzinowa operator prasy G3 taryfikator", "hr", mode="bm25")
    assert hits[0].chunk.doc_id == "TAR"


def test_hybrid_finds_the_right_section(kb):
    hits = kb.index.search("ile dni urlopu na żądanie", "robotnik", mode="hybrid_rerank", k=3)
    assert hits[0].chunk.chunk_id == "URL@3.0#2"


def test_tokenizer_folds_diacritics_and_stems():
    assert tokenize("Żądanie urlopów") == tokenize("zadanie urlopow")
    assert "urlopo" in tokenize("urlopowy")


def test_spec_files_are_not_loaded_as_documents():
    from cka import DOCS_DIR
    docs = load_documents(DOCS_DIR)
    assert all(d.path.endswith(".md") and "_v" in d.path for d in docs)
