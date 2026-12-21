"""The search index built inside the server process, for hosting without a vector database."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from tracevault.core.settings import Settings
from tracevault.indexing.cli import build_embedder, build_store, fill_embedded, main
from tracevault.indexing.store import StoreError
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.rules import can_read
from tracevault.retrieval.retriever import Retriever


@pytest.fixture(scope="module")
def built():
    settings = Settings(embedded_index=True, _env_file=None)
    embedder = build_embedder("fake", settings)
    store = build_store(settings, embedder)
    fill_embedded(store, embedder)
    return store, embedder


def test_it_is_off_unless_asked_for():
    assert Settings(_env_file=None).embedded_index is False


def test_the_whole_library_is_indexed_in_memory(built):
    store, _ = built
    assert store.exists() and store.count() == 91
    assert len(store.state()) == 49


def test_building_twice_changes_nothing(built):
    store, embedder = built
    fill_embedded(store, embedder)
    assert store.count() == 91


def test_every_person_gets_only_documents_they_may_read(built):
    store, embedder = built
    retriever = Retriever(store, embedder, candidates=200, max_sources=100, token_budget=1_000_000)
    from tracevault.ingestion.chunk_report import DEFAULT_ROOT
    from tracevault.ingestion.frontmatter import load_corpus
    from tracevault.policy.models import Document

    docs = {d.meta.doc_id: d.meta for d in load_corpus(DEFAULT_ROOT)}
    for user in DEMO_USERS.values():
        found = {s.doc_id for s in retriever.search("policy and process for staff", user)}
        for doc_id in found:
            meta = docs[doc_id]
            assert meta.status == "current"
            assert can_read(user, Document(doc_id, meta.department, meta.access_level))


def test_parallel_searches_agree(built):
    store, embedder = built
    retriever = Retriever(store, embedder)
    asha = DEMO_USERS["asha"]
    expected = [s.doc_id for s in retriever.search("How long must a password be?", asha)]
    with ThreadPoolExecutor(16) as pool:
        results = list(
            pool.map(
                lambda _: [
                    s.doc_id for s in retriever.search("How long must a password be?", asha)
                ],
                range(64),
            )
        )
    assert all(r == expected for r in results)


def test_without_embedded_mode_a_missing_key_is_a_clear_error():
    settings = Settings(_env_file=None)
    with pytest.raises(StoreError, match="QDRANT_API_KEY"):
        build_store(settings, build_embedder("fake", settings))


def test_the_sync_command_explains_there_is_nothing_to_sync(monkeypatch, capsys):
    monkeypatch.setenv("EMBEDDED_INDEX", "true")
    assert main(["status"]) == 2
    assert "rebuilt at every start" in capsys.readouterr().out
