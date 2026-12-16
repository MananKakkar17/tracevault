"""The document library shows and serves only what the user may read."""

import pytest

from tracevault.indexing.sync import sync_corpus
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import Document
from tracevault.policy.rules import can_read
from tracevault.retrieval.library import DocumentLibrary


@pytest.fixture
def library(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    return DocumentLibrary(store), load_corpus(corpus_copy)


@pytest.mark.parametrize("name", list(DEMO_USERS))
def test_the_list_is_exactly_the_readable_current_documents(library, name):
    shelf, documents = library
    user = DEMO_USERS[name]
    expected = sorted(
        d.meta.doc_id
        for d in documents
        if d.meta.status == "current"
        and can_read(user, Document(d.meta.doc_id, d.meta.department, d.meta.access_level))
    )
    assert [info.doc_id for info in shelf.list(user)] == expected


def test_forbidden_outdated_and_missing_documents_are_all_just_not_found(library):
    shelf, _ = library
    asha = DEMO_USERS["asha"]
    info, text = shelf.get(asha, "SEC-003")
    assert info.title == "Password and MFA Standard" and "14 characters" in text
    assert shelf.get(asha, "HR-007") is None, "admin only"
    assert shelf.get(asha, "FIN-010") is None, "superseded"
    assert shelf.get(asha, "ZZ-999") is None, "does not exist"
    assert shelf.get(DEMO_USERS["dev"], "HR-007") is not None
