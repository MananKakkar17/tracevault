"""The index against a real Qdrant: skip-unchanged sync, and access filtering inside the search."""

import pytest
from qdrant_client import models

from tracevault.indexing.store import DENSE, SPARSE
from tracevault.indexing.sync import sync_corpus
from tracevault.ingestion.chunker import chunk_corpus
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.models import Document, Role, User
from tracevault.policy.qdrant_filter import acl_filter
from tracevault.policy.rules import can_read

USERS = {
    "asha": User("asha", Role.EMPLOYEE, "engineering"),
    "rohan": User("rohan", Role.EMPLOYEE, "hr"),
    "neha": User("neha", Role.MANAGER, "hr"),
    "imran": User("imran", Role.MANAGER, "finance"),
    "dev": User("dev", Role.ADMIN, "security"),
}


def chunks_of(root, doc_id):
    return next(len(i.chunks) for i in chunk_corpus(root) if i.parent.parent_id == doc_id)


def total_chunks(root):
    return sum(len(item.chunks) for item in chunk_corpus(root))


def readable(root, user):
    return {
        d.meta.doc_id
        for d in load_corpus(root)
        if can_read(user, Document(d.meta.doc_id, d.meta.department, d.meta.access_level))
    }


def search_keywords(store, sparse, query, user, limit=5):
    vector = sparse.encode_query(query)
    result = store.client.query_points(
        store.collection,
        query=models.SparseVector(indices=vector.indices, values=vector.values),
        using=SPARSE,
        query_filter=acl_filter(user),
        limit=limit,
        with_payload=["doc_id"],
    )
    return [point.payload["doc_id"] for point in result.points]


def test_first_sync_indexes_every_chunk(store, embedder, sparse, corpus_copy):
    report = sync_corpus(corpus_copy, store, embedder, sparse)
    assert len(report.added) == 49
    assert store.count() == total_chunks(corpus_copy) == embedder.texts_embedded


def test_a_second_sync_does_nothing(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    embedded_before = embedder.texts_embedded
    report = sync_corpus(corpus_copy, store, embedder, sparse)
    assert len(report.unchanged) == 49
    assert not (report.added or report.reembedded or report.metadata_updated or report.deleted)
    assert embedder.texts_embedded == embedded_before, "no embedding calls for unchanged files"


def test_a_dry_run_changes_nothing(store, embedder, sparse, corpus_copy):
    report = sync_corpus(corpus_copy, store, embedder, sparse, dry_run=True)
    assert report.dry_run and len(report.added) == 49
    assert not store.exists() and embedder.texts_embedded == 0


def test_changed_text_re_embeds_only_that_document(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    before = embedder.texts_embedded
    path = corpus_copy / "hr" / "grievance-procedure.md"
    path.write_text(
        path.read_text(encoding="utf-8") + "\n## Extra\nA new sentence.\n", encoding="utf-8"
    )

    report = sync_corpus(corpus_copy, store, embedder, sparse)

    assert report.reembedded == ("HR-011",) and not report.added
    assert embedder.texts_embedded - before == chunks_of(corpus_copy, "HR-011")
    assert store.count() == total_chunks(corpus_copy), "stale chunks were removed"


def test_an_access_change_updates_in_place_without_embedding(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    before = embedder.texts_embedded
    assert "HR-011" in store.doc_ids_matching(acl_filter(USERS["asha"]))

    path = corpus_copy / "hr" / "grievance-procedure.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "access_level: all_staff", "access_level: department"
        ),
        encoding="utf-8",
    )
    report = sync_corpus(corpus_copy, store, embedder, sparse)

    assert report.metadata_updated == ("HR-011",)
    assert embedder.texts_embedded == before, "an access change must not call the embedding API"
    assert "HR-011" not in store.doc_ids_matching(acl_filter(USERS["asha"])), "revoked at once"
    assert "HR-011" in store.doc_ids_matching(acl_filter(USERS["rohan"]))


def test_a_removed_file_is_removed_from_the_index(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    (corpus_copy / "hr" / "grievance-procedure.md").unlink()
    report = sync_corpus(corpus_copy, store, embedder, sparse)
    assert report.deleted == ("HR-011",)
    assert "HR-011" not in store.doc_ids_matching()


@pytest.mark.parametrize("name", list(USERS))
def test_the_search_filter_agrees_with_the_policy_for_every_user(
    store, embedder, sparse, corpus_copy, name
):
    sync_corpus(corpus_copy, store, embedder, sparse)
    in_index = store.doc_ids_matching(acl_filter(USERS[name]))
    assert in_index == readable(corpus_copy, USERS[name])


def test_a_point_with_a_corrupted_access_level_is_invisible_even_to_admins(
    store, embedder, sparse, corpus_copy
):
    sync_corpus(corpus_copy, store, embedder, sparse)
    store.upsert(
        [
            models.PointStruct(
                id="00000000-0000-0000-0000-000000000001",
                vector={
                    DENSE: [1.0] + [0.0] * (embedder.dimensions - 1),
                    SPARSE: models.SparseVector(indices=[1], values=[1.0]),
                },
                payload={"doc_id": "ROGUE-999", "access_level": "top_secret", "department": "hr"},
            )
        ]
    )
    assert "ROGUE-999" in store.doc_ids_matching()
    for user in USERS.values():
        assert "ROGUE-999" not in store.doc_ids_matching(acl_filter(user))


def test_keyword_search_finds_exact_codes_and_respects_access(store, embedder, sparse, corpus_copy):
    sync_corpus(corpus_copy, store, embedder, sparse)
    assert "SEC-003" in search_keywords(store, sparse, "SEC-STD-204", USERS["asha"], limit=3)
    assert "FIN-001" in search_keywords(
        store, sparse, "FIN-EXP-12 travel claim", USERS["asha"], limit=3
    )

    # The salary band numbers live in an admin-only document.
    question = "salary bands L3 band minimum maximum LPA"
    assert search_keywords(store, sparse, question, USERS["dev"])[0] == "HR-007"
    for name in ("asha", "rohan", "neha", "imran"):
        assert "HR-007" not in search_keywords(store, sparse, question, USERS[name], limit=20)
