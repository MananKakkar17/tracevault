"""Embedding providers that need no download: the fake one, and the local one's safety checks."""

import math

import pytest

from tracevault.indexing.embeddings import EmbeddingError, FakeEmbedder, LocalEmbedder


def test_the_fake_embedder_is_deterministic_normalised_and_counts_texts():
    fake = FakeEmbedder()
    first = fake.embed_documents(["parental leave weeks", "password length"])
    again = fake.embed_documents(["parental leave weeks"])
    assert first[0] == again[0]
    assert len(first[0]) == fake.dimensions
    assert math.isclose(sum(x * x for x in first[0]), 1.0, rel_tol=1e-9)
    assert fake.texts_embedded == 3


def test_the_fake_embedder_puts_similar_texts_closer_together():
    fake = FakeEmbedder()
    a, b, c = fake.embed_documents(
        ["password length rules", "password length requirement", "office parking permits"]
    )
    dot = lambda x, y: sum(p * q for p, q in zip(x, y, strict=True))  # noqa: E731
    assert dot(a, b) > dot(a, c)


def test_the_local_embedder_does_not_load_the_model_until_it_is_used():
    embedder = LocalEmbedder()
    assert embedder._model is None
    assert (embedder.model_name, embedder.dimensions) == ("BAAI/bge-small-en-v1.5", 384)


def test_a_wrong_vector_size_from_the_model_is_caught():
    embedder = LocalEmbedder(dimensions=384)
    with pytest.raises(EmbeddingError, match="dimensions"):
        embedder._check([[0.0] * 10])
