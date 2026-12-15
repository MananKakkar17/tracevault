"""Turn text into dense vectors. One interface, interchangeable providers.

LocalEmbedder runs a free model on this machine. FakeEmbedder is a deterministic
stand-in for tests, so the pipeline can be checked without downloading anything.
A hosted provider can be added later by implementing the same interface.
"""

import hashlib
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from tracevault.indexing.sparse import tokenize

DEFAULT_MODEL_CACHE = Path(__file__).resolve().parents[3] / ".model_cache"


class EmbeddingError(RuntimeError):
    """Embedding failed in a way the caller should show to the user."""


class EmbeddingProvider(Protocol):
    model_name: str
    dimensions: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class LocalEmbedder:
    """A free embedding model that runs on this machine through FastEmbed (ONNX).

    The model files are downloaded from Hugging Face the first time it is used, then cached.
    """

    def __init__(
        self,
        model: str = "BAAI/bge-small-en-v1.5",
        dimensions: int = 384,
        *,
        cache_dir: str | None = None,
    ) -> None:
        self.model_name = model
        self.dimensions = dimensions
        # Keep the model beside the project, not in the Windows temp folder (which gets cleaned).
        self._cache_dir = cache_dir or str(DEFAULT_MODEL_CACHE)
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding  # imported late: it is slow to import

            self._model = TextEmbedding(self.model_name, cache_dir=self._cache_dir)
        return self._model

    def _check(self, vectors: list[list[float]]) -> list[list[float]]:
        for vector in vectors:
            if len(vector) != self.dimensions:
                raise EmbeddingError(
                    f"{self.model_name} produced {len(vector)} dimensions, "
                    f"expected {self.dimensions}"
                )
        return vectors

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        model = self._load()
        return self._check([v.tolist() for v in model.embed(list(texts), batch_size=16)])

    def embed_query(self, text: str) -> list[float]:
        model = self._load()
        return self._check([v.tolist() for v in model.query_embed(text)])[0]


class FakeEmbedder:
    """Deterministic, offline embedder for tests: hashes words into a 64-dimension vector."""

    model_name = "fake-hash-64"
    dimensions = 64

    def __init__(self) -> None:
        self.texts_embedded = 0

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.texts_embedded += len(texts)
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
            number = int.from_bytes(digest, "big")
            vector[number % self.dimensions] += 1.0 if (number >> 8) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]
