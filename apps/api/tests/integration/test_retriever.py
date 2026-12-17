"""Retrieval against a real Qdrant: permissions, current versions and the token budget."""

import pytest
from qdrant_client import models

from tracevault.indexing.sync import sync_corpus
from tracevault.ingestion.chunker import estimate_tokens
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import Document
from tracevault.policy.rules import can_read
from tracevault.retrieval import retriever as retriever_module
from tracevault.retrieval.retriever import Retriever

SUPERSEDED = {"HR-002", "HR-004", "SEC-013", "FIN-010"}


def everything(store, embedder) -> Retriever:
    """A retriever with no practical limits, so a test sees all that could ever come back."""
    return Retriever(store, embedder, candidates=500, max_sources=100, token_budget=100_000)


def readable(root, user) -> set[str]:
    return {
        d.meta.doc_id
        for d in load_corpus(root)
        if d.meta.status == "current"
        and can_read(user, Document(d.meta.doc_id, d.meta.department, d.meta.access_level))
    }


@pytest.fixture
def indexed(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    return store


@pytest.mark.parametrize("name", list(DEMO_USERS))
def test_each_user_can_retrieve_exactly_their_current_documents(
    indexed, embedder, corpus_copy, name
):
    found = everything(indexed, embedder).search("policy", DEMO_USERS[name])
    doc_ids = [s.doc_id for s in found]
    assert len(doc_ids) == len(set(doc_ids)), "one source per document"
    assert set(doc_ids) == readable(corpus_copy, DEMO_USERS[name])
    assert not SUPERSEDED & set(doc_ids), "old versions are never retrieved"


def test_the_token_budget_and_source_limit_are_respected(indexed, embedder):
    small = Retriever(indexed, embedder, max_sources=3, token_budget=300)
    found = small.search("travel expenses", DEMO_USERS["dev"])
    assert 0 < len(found) <= 3
    assert sum(estimate_tokens(s.text) for s in found) <= 300


def test_the_second_permission_check_holds_even_if_the_search_filter_is_broken(
    indexed, embedder, corpus_copy, monkeypatch
):
    monkeypatch.setattr(retriever_module, "search_filter", lambda user: models.Filter())
    found = {s.doc_id for s in everything(indexed, embedder).search("salary", DEMO_USERS["asha"])}
    allowed = {
        d.meta.doc_id
        for d in load_corpus(corpus_copy)
        if can_read(
            DEMO_USERS["asha"],
            Document(d.meta.doc_id, d.meta.department, d.meta.access_level),
        )
    }
    assert found <= allowed
    assert "HR-007" not in found


@pytest.mark.parametrize("question", ["PT-2026-014", "Salary Bands 2026 HR-007"])
def test_exact_words_from_a_forbidden_document_do_not_reach_it(
    indexed, embedder, corpus_copy, question
):
    # The keyword half of the search is the one an exact code or title would slip through.
    asha = DEMO_USERS["asha"]
    found = {s.doc_id for s in everything(indexed, embedder).search(question, asha)}
    assert found <= readable(corpus_copy, asha)


@pytest.mark.parametrize("question", ["", "of the and", "???"])
def test_a_question_without_any_keywords_still_searches(indexed, embedder, question):
    assert Retriever(indexed, embedder).search(question, DEMO_USERS["asha"])


def test_the_fingerprint_lists_only_what_this_person_may_read_now(indexed, embedder, corpus_copy):
    retriever = Retriever(indexed, embedder)
    wanted = ("HR-005", "HR-007", "HR-002")  # readable, admin only, superseded
    assert {d for d, _, _ in retriever.fingerprint(DEMO_USERS["asha"], wanted)} == {"HR-005"}
    assert {d for d, _, _ in retriever.fingerprint(DEMO_USERS["dev"], wanted)} == {
        "HR-005",
        "HR-007",
    }
