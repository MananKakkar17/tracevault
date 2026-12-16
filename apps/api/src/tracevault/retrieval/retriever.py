"""Baseline retrieval: meaning search, filtered by permission and version, small to big.

1. Search the small chunks, with the access rule and "current version only" applied
   inside the search, so forbidden or outdated text is never a candidate.
2. Hand the model each matching chunk's whole parent document, best first, until the
   token budget is full.
"""

import logging
from dataclasses import dataclass

from qdrant_client import models

from tracevault.indexing.embeddings import EmbeddingProvider
from tracevault.indexing.store import DENSE, ChunkStore
from tracevault.ingestion.chunker import estimate_tokens
from tracevault.policy.models import AccessLevel, Document, User
from tracevault.policy.qdrant_filter import acl_filter
from tracevault.policy.rules import can_read

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Source:
    doc_id: str
    title: str
    version: int
    effective_date: str
    text: str
    score: float


def search_filter(user: User) -> models.Filter:
    current = models.FieldCondition(key="status", match=models.MatchValue(value="current"))
    return models.Filter(must=[acl_filter(user), current])


def is_allowed(user: User, payload: dict) -> bool:
    """Second, independent permission check on what came back (defence in depth)."""
    try:
        document = Document(
            payload["doc_id"], payload["department"], AccessLevel(payload["access_level"])
        )
    except (KeyError, ValueError):
        return False
    return can_read(user, document)


class Retriever:
    def __init__(
        self,
        store: ChunkStore,
        embedder: EmbeddingProvider,
        *,
        candidates: int = 20,
        max_sources: int = 4,
        token_budget: int = 2500,  # the free plan allows 8,000 tokens a minute in total
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.candidates = candidates
        self.max_sources = max_sources
        self.token_budget = token_budget

    def search(self, question: str, user: User) -> list[Source]:
        hits = self.store.client.query_points(
            self.store.collection,
            query=self.embedder.embed_query(question),
            using=DENSE,
            query_filter=search_filter(user),
            limit=self.candidates,
            with_payload=True,
        ).points

        sources: list[Source] = []
        seen: set[str] = set()
        remaining = self.token_budget
        for hit in hits:
            payload = hit.payload or {}
            if not is_allowed(user, payload):
                log.error("search returned a chunk %s may not read; dropped", user.user_id)
                continue
            doc_id = payload["doc_id"]
            if doc_id in seen:
                continue
            text = payload["parent_text"]
            if estimate_tokens(text) > remaining:
                text = payload["text"]  # the whole document does not fit: use the matching part
            if estimate_tokens(text) > remaining:
                continue
            seen.add(doc_id)
            remaining -= estimate_tokens(text)
            sources.append(
                Source(
                    doc_id=doc_id,
                    title=payload["title"],
                    version=payload["version"],
                    effective_date=str(payload["effective_date"]),
                    text=text,
                    score=hit.score,
                )
            )
            if len(sources) == self.max_sources:
                break
        return sources
