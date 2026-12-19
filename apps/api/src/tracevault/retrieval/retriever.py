"""Hybrid retrieval: meaning and keywords, filtered by permission and version, small to big.

1. Search the small chunks twice, by meaning (dense vectors) and by exact words (BM25),
   with the access rule and "current version only" applied inside both searches, so
   forbidden or outdated text is never a candidate.
2. Merge the two rankings by position (weighted reciprocal rank fusion).
3. Hand the model each matching chunk's whole parent document, best first, until the
   token budget is full.

Why these settings, and why no reranker: docs/adr/0006.
"""

import logging
from dataclasses import dataclass

from qdrant_client import models

from tracevault.indexing.embeddings import EmbeddingProvider
from tracevault.indexing.sparse import SparseEncoder
from tracevault.indexing.store import DENSE, SPARSE, ChunkStore
from tracevault.ingestion.chunker import estimate_tokens
from tracevault.policy.models import AccessLevel, Document, User
from tracevault.policy.qdrant_filter import acl_filter
from tracevault.policy.rules import can_read

log = logging.getLogger(__name__)

# Measured on the golden questions: meaning counts twice as much as keywords.
FUSION = models.RrfQuery(rrf=models.Rrf(k=2, weights=[2.0, 1.0]))


@dataclass(frozen=True)
class Source:
    doc_id: str
    title: str
    version: int
    effective_date: str
    text: str
    score: float
    access_level: str = ""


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
        self.keywords = SparseEncoder()

    def _candidates(self, question: str, user: User) -> list[models.ScoredPoint]:
        allowed_only = search_filter(user)
        words = self.keywords.encode_query(question)
        # Each half is filtered on its own: a forbidden chunk must not even take a place.
        halves = [
            models.Prefetch(
                query=self.embedder.embed_query(question),
                using=DENSE,
                filter=allowed_only,
                limit=self.candidates * 2,
            ),
            models.Prefetch(
                query=models.SparseVector(indices=words.indices, values=words.values),
                using=SPARSE,
                filter=allowed_only,
                limit=self.candidates * 2,
            ),
        ]
        return self.store.client.query_points(
            self.store.collection,
            prefetch=halves,
            query=FUSION,
            query_filter=allowed_only,
            limit=self.candidates,
            with_payload=True,
        ).points

    def fingerprint(self, user: User, doc_ids: tuple[str, ...]) -> frozenset[tuple[str, str, str]]:
        """Which of these documents the person can read now, and in which version."""
        these = models.FieldCondition(key="doc_id", match=models.MatchAny(any=list(doc_ids)))
        points, _ = self.store.client.scroll(
            self.store.collection,
            scroll_filter=models.Filter(must=[search_filter(user), these]),
            limit=1000,
            with_payload=True,
            with_vectors=False,
        )
        return frozenset(
            (p["doc_id"], p.get("content_hash", ""), p.get("meta_hash", ""))
            for p in (point.payload for point in points)
            if p and is_allowed(user, p)
        )

    def search(self, question: str, user: User) -> list[Source]:
        hits = self._candidates(question, user)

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
                    access_level=payload["access_level"],
                )
            )
            if len(sources) == self.max_sources:
                break
        return sources
