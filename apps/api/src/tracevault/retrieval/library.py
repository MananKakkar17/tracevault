"""Browse and read documents, under the same permission filter as search."""

from dataclasses import dataclass

from qdrant_client import models

from tracevault.indexing.store import ChunkStore
from tracevault.policy.models import User
from tracevault.retrieval.retriever import is_allowed, search_filter


@dataclass(frozen=True)
class DocumentInfo:
    doc_id: str
    title: str
    department: str
    access_level: str
    version: int
    effective_date: str


def _info(payload: dict) -> DocumentInfo:
    return DocumentInfo(
        doc_id=payload["doc_id"],
        title=payload["title"],
        department=payload["department"],
        access_level=payload["access_level"],
        version=payload["version"],
        effective_date=str(payload["effective_date"]),
    )


class DocumentLibrary:
    def __init__(self, store: ChunkStore) -> None:
        self.store = store

    def _payloads(self, user: User, query_filter: models.Filter, fields: list[str]) -> list[dict]:
        found: dict[str, dict] = {}
        offset = None
        while True:
            points, offset = self.store.client.scroll(
                self.store.collection,
                scroll_filter=query_filter,
                limit=256,
                offset=offset,
                with_payload=fields,
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                if is_allowed(user, payload):
                    found.setdefault(payload["doc_id"], payload)
            if offset is None:
                return [found[doc_id] for doc_id in sorted(found)]

    def list(self, user: User) -> list[DocumentInfo]:
        fields = ["doc_id", "title", "department", "access_level", "version", "effective_date"]
        return [_info(p) for p in self._payloads(user, search_filter(user), fields)]

    def get(self, user: User, doc_id: str) -> tuple[DocumentInfo, str] | None:
        """None both when the document does not exist and when this user may not read it."""
        wanted = models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))
        query_filter = models.Filter(must=[search_filter(user), wanted])
        fields = [
            "doc_id",
            "title",
            "department",
            "access_level",
            "version",
            "effective_date",
            "parent_text",
        ]
        payloads = self._payloads(user, query_filter, fields)
        if not payloads:
            return None
        return _info(payloads[0]), payloads[0]["parent_text"]
