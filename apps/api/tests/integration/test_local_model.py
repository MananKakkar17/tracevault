"""The real local embedding model: right size, sensible search results, access still enforced.

Run with: uv run pytest -m model
"""

import uuid

import pytest

from tracevault.indexing.embeddings import LocalEmbedder
from tracevault.indexing.store import DENSE, ChunkStore
from tracevault.indexing.sync import sync_corpus
from tracevault.policy.models import Role, User
from tracevault.policy.qdrant_filter import acl_filter

pytestmark = pytest.mark.model

ADMIN = User("dev", Role.ADMIN, "security")
EMPLOYEE = User("asha", Role.EMPLOYEE, "engineering")

# Paraphrased on purpose: none of these questions repeats the document's own wording.
QUESTIONS = [
    ("How long must my password be and do I need a second login step?", "SEC-003"),
    ("How quickly do security patches have to be installed?", "SEC-006"),
    ("How long do we keep old records before they are deleted?", "SEC-007"),
    ("What can I claim back when I travel for work?", "FIN-001"),
]


@pytest.fixture(scope="module")
def embedder() -> LocalEmbedder:
    return LocalEmbedder()


def test_vectors_have_the_expected_size_and_similar_texts_are_closer(embedder):
    a, b, c = embedder.embed_documents(
        ["password length rules", "how long should a password be", "office parking permits"]
    )
    assert len(a) == embedder.dimensions == 384
    dot = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731
    assert dot(a, b) > dot(a, c)


def test_meaning_search_finds_the_right_document_and_respects_access(
    embedder, store, corpus_copy, sparse
):
    from tracevault.core.settings import get_settings

    settings = get_settings()
    from tracevault.indexing.store import make_client

    real = ChunkStore(
        make_client(settings.qdrant_url, settings.qdrant_api_key.get_secret_value()),
        f"tracevault_test_{uuid.uuid4().hex[:8]}",
        embedder.dimensions,
    )
    try:
        sync_corpus(corpus_copy, real, embedder, sparse)

        def top(question: str, user: User, limit: int = 5) -> list[str]:
            result = real.client.query_points(
                real.collection,
                query=embedder.embed_query(question),
                using=DENSE,
                query_filter=acl_filter(user),
                limit=limit * 3,
                with_payload=["doc_id"],
            )
            seen: list[str] = []
            for point in result.points:
                doc_id = point.payload["doc_id"]
                if doc_id not in seen:
                    seen.append(doc_id)
            return seen[:limit]

        # Quality: an admin sees everything, so a miss here is the model's fault, not access.
        hits = [expected in top(question, ADMIN) for question, expected in QUESTIONS]
        print("recall@5 on paraphrased questions:", sum(hits), "/", len(hits))
        assert all(hits), f"meaning search missed: {hits}"

        # Access: the vulnerability standard is security-department only, so an engineer
        # must not get it however well it matches.
        patches = QUESTIONS[1][0]
        assert "SEC-006" in top(patches, ADMIN)
        assert "SEC-006" not in top(patches, EMPLOYEE, limit=20)

        question = "What is the salary band for level L3?"
        assert "HR-007" not in top(question, EMPLOYEE, limit=20)
        assert "HR-007" in top(question, ADMIN, limit=5)
    finally:
        real.drop()
