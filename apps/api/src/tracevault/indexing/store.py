"""A thin wrapper around Qdrant.

One collection holds every chunk with two vectors (meaning and keywords) and a
payload that carries the access fields. Those fields are indexed so access
filtering is applied inside the search, not after it.
"""

import re
import threading
import warnings
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient, models

DENSE = "dense"
SPARSE = "bm25"

# Fields we filter on get an index. Without one, filtering scans every point.
KEYWORD_INDEXES = ("doc_id", "parent_id", "department", "access_level", "status")
INTEGER_INDEXES = ("version",)


def collection_name(prefix: str, model: str) -> str:
    """One collection per embedding model, so vectors from different models never mix."""
    slug = re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")
    return f"{prefix}_chunks_{slug}"


def make_client(url: str, api_key: str) -> QdrantClient:
    with warnings.catch_warnings():
        # We use an API key over plain http only for localhost during development.
        warnings.filterwarnings("ignore", message=".*insecure connection.*")
        return QdrantClient(url=url, api_key=api_key, timeout=30)


class _Locked:
    """Runs one call at a time. Qdrant's in-process mode has no locks of its own, and the web
    server answers several questions in parallel."""

    def __init__(self, client: QdrantClient) -> None:
        self._client = client
        self._lock = threading.RLock()

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._client, name)
        if not callable(attribute):
            return attribute

        def call(*args: Any, **kwargs: Any) -> Any:
            with self._lock:
                return attribute(*args, **kwargs)

        return call


def make_embedded_client() -> QdrantClient:
    """A search index that lives in this process's memory (see Settings.embedded_index)."""
    with warnings.catch_warnings():
        # Payload indexes only speed up a server; the in-process index has 91 chunks.
        warnings.filterwarnings("ignore", message=".*Payload indexes have no effect.*")
        return _Locked(QdrantClient(":memory:"))  # type: ignore[return-value]


@dataclass
class DocState:
    doc_id: str
    content_hash: str
    meta_hash: str
    point_ids: list[str] = field(default_factory=list)


class StoreError(RuntimeError):
    pass


class ChunkStore:
    def __init__(self, client: QdrantClient, collection: str, dimensions: int) -> None:
        self.client = client
        self.collection = collection
        self.dimensions = dimensions

    # ---------------------------------------------------------------- collection
    def exists(self) -> bool:
        return self.client.collection_exists(self.collection)

    def ensure_collection(self) -> None:
        if self.exists():
            info = self.client.get_collection(self.collection)
            dense = info.config.params.vectors
            size = dense[DENSE].size if isinstance(dense, dict) and DENSE in dense else None
            if size != self.dimensions:
                raise StoreError(
                    f"collection {self.collection} has vectors of size {size}, "
                    f"but the embedder produces {self.dimensions}"
                )
            return
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config={
                DENSE: models.VectorParams(size=self.dimensions, distance=models.Distance.COSINE)
            },
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*Payload indexes have no effect.*")
            for name in KEYWORD_INDEXES:
                self.client.create_payload_index(
                    self.collection, name, field_schema=models.PayloadSchemaType.KEYWORD
                )
            for name in INTEGER_INDEXES:
                self.client.create_payload_index(
                    self.collection, name, field_schema=models.PayloadSchemaType.INTEGER
                )

    def drop(self) -> None:
        if self.exists():
            self.client.delete_collection(self.collection)

    # ---------------------------------------------------------------- writing
    def upsert(self, points: list[models.PointStruct]) -> None:
        for start in range(0, len(points), 64):
            self.client.upsert(self.collection, points=points[start : start + 64], wait=True)

    def delete_points(self, point_ids: list[str]) -> None:
        if point_ids:
            self.client.delete(
                self.collection, points_selector=models.PointIdsList(points=point_ids), wait=True
            )

    def delete_documents(self, doc_ids: list[str]) -> None:
        if doc_ids:
            flt = models.Filter(
                must=[models.FieldCondition(key="doc_id", match=models.MatchAny(any=doc_ids))]
            )
            self.client.delete(
                self.collection, points_selector=models.FilterSelector(filter=flt), wait=True
            )

    def update_metadata(self, doc_id: str, payload: dict[str, Any]) -> None:
        """Change a document's payload (access level, status...) without touching its vectors."""
        flt = models.Filter(
            must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))]
        )
        self.client.set_payload(self.collection, payload=payload, points=flt, wait=True)

    # ---------------------------------------------------------------- reading
    def count(self) -> int:
        return self.client.count(self.collection, exact=True).count

    def state(self) -> dict[str, DocState]:
        """What the index currently holds, per document (read from the payloads)."""
        found: dict[str, DocState] = {}
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection,
                limit=256,
                offset=offset,
                with_payload=["doc_id", "content_hash", "meta_hash"],
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                doc_id = payload.get("doc_id")
                if not doc_id:
                    continue
                entry = found.setdefault(
                    doc_id,
                    DocState(doc_id, payload.get("content_hash", ""), payload.get("meta_hash", "")),
                )
                entry.point_ids.append(str(point.id))
            if offset is None:
                return found

    def doc_ids_matching(self, query_filter: models.Filter | None = None) -> set[str]:
        ids: set[str] = set()
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection,
                scroll_filter=query_filter,
                limit=256,
                offset=offset,
                with_payload=["doc_id"],
                with_vectors=False,
            )
            ids.update(str(p.payload["doc_id"]) for p in points if p.payload)
            if offset is None:
                return ids
