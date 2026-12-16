"""Fixtures for tests that need the real Qdrant from docker compose (skipped if it is down)."""

import os
import shutil
import uuid
from pathlib import Path

import pytest

from tracevault.core.settings import get_settings
from tracevault.indexing.embeddings import FakeEmbedder
from tracevault.indexing.sparse import SparseEncoder
from tracevault.indexing.store import ChunkStore, make_client

CORPUS = Path(__file__).resolve().parents[4] / "data" / "corpus"


def unavailable(reason: str) -> None:
    """Skip on a laptop without Docker, but fail in CI, where a skip would hide a problem."""
    if os.environ.get("TRACEVAULT_REQUIRE_SERVICES"):
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def store():
    try:
        settings = get_settings()
        client = make_client(settings.qdrant_url, settings.qdrant_api_key.get_secret_value())
        client.get_collections()
    except Exception as exc:  # noqa: BLE001
        unavailable(f"Qdrant is not available ({type(exc).__name__}); run: docker compose up -d")
    chunk_store = ChunkStore(
        client, f"tracevault_test_{uuid.uuid4().hex[:8]}", FakeEmbedder.dimensions
    )
    yield chunk_store
    chunk_store.drop()


@pytest.fixture
def corpus_copy(tmp_path) -> Path:
    target = tmp_path / "corpus"
    shutil.copytree(CORPUS, target)
    return target


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def sparse() -> SparseEncoder:
    return SparseEncoder()
