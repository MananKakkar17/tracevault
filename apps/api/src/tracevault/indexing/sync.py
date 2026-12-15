"""Bring the index in line with the corpus folder, doing as little work as possible.

For every document we keep two fingerprints in the index:
  content_hash: title, body and chunking settings. A change means re-chunk and re-embed.
  meta_hash:    department, access level, status, version... A change only updates
                the payload: no embedding call, and an access change takes effect at once.
A document that disappeared from the folder is removed from the index.
"""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from qdrant_client import models

from tracevault.indexing.embeddings import EmbeddingProvider
from tracevault.indexing.sparse import SparseEncoder
from tracevault.indexing.store import DENSE, SPARSE, ChunkStore, DocState
from tracevault.ingestion.chunker import (
    DEFAULT_CONFIG,
    Chunk,
    ChunkedDocument,
    ChunkingConfig,
    chunk_corpus,
)

# Bump when chunking or keyword encoding changes, to force a re-index of everything.
PIPELINE_VERSION = "chunker-2/bm25-1"


@dataclass(frozen=True)
class SyncReport:
    added: tuple[str, ...] = ()
    reembedded: tuple[str, ...] = ()
    metadata_updated: tuple[str, ...] = ()
    unchanged: tuple[str, ...] = ()
    deleted: tuple[str, ...] = ()
    texts_embedded: int = 0
    chunks_written: int = 0
    dry_run: bool = False
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        label = "DRY RUN, nothing was changed\n" if self.dry_run else ""
        return (
            f"{label}added {len(self.added)} | re-embedded {len(self.reembedded)} | "
            f"metadata updated {len(self.metadata_updated)} | unchanged {len(self.unchanged)} | "
            f"deleted {len(self.deleted)}\n"
            f"chunks written {self.chunks_written} | texts embedded {self.texts_embedded}"
        )


def _digest(material: str) -> str:
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def content_hash(item: ChunkedDocument, config: ChunkingConfig) -> str:
    parent = item.parent
    parts = [
        PIPELINE_VERSION,
        str(config.min_child_tokens),
        str(config.max_child_tokens),
        parent.title,
        parent.text,
    ]
    return _digest("\x1f".join(parts))


def metadata_payload(item: ChunkedDocument) -> dict[str, Any]:
    parent = item.parent
    return {
        "department": parent.department,
        "access_level": parent.access_level.value,
        "status": parent.status,
        "version": parent.version,
        "effective_date": item.chunks[0].effective_date,
        "source_file": parent.source_file,
        "doc_hash": parent.doc_hash,
    }


def meta_hash(payload: dict[str, Any]) -> str:
    stable = {key: value for key, value in payload.items() if key != "doc_hash"}
    return _digest(json.dumps(stable, sort_keys=True))


def _point(
    chunk: Chunk,
    item: ChunkedDocument,
    dense: list[float],
    sparse: SparseEncoder,
    hashes: dict[str, str],
    model: str,
) -> models.PointStruct:
    keywords = sparse.encode_document(chunk.embed_text)
    payload = {
        **metadata_payload(item),
        **hashes,
        "chunk_id": chunk.chunk_id,
        "doc_id": chunk.doc_id,
        "parent_id": chunk.parent_id,
        "chunk_index": chunk.index,
        "title": chunk.title,
        "section_header": chunk.section_header,
        "text": chunk.text,
        "token_estimate": chunk.token_estimate,
        "page_number": chunk.page_number,
        # The parent lives in the same payload, so the same access filter protects it
        # and there is no second lookup that could bypass the rules.
        "parent_text": item.parent.text,
        "embedding_model": model,
    }
    return models.PointStruct(
        id=chunk.point_id,
        vector={
            DENSE: dense,
            SPARSE: models.SparseVector(indices=keywords.indices, values=keywords.values),
        },
        payload=payload,
    )


def sync_corpus(
    root: Path,
    store: ChunkStore,
    embedder: EmbeddingProvider,
    sparse: SparseEncoder,
    config: ChunkingConfig = DEFAULT_CONFIG,
    *,
    dry_run: bool = False,
) -> SyncReport:
    documents = chunk_corpus(root, config)
    if dry_run and not store.exists():
        current: dict[str, DocState] = {}
    else:
        store.ensure_collection()
        current = store.state()

    by_id = {item.parent.parent_id: item for item in documents}
    added, reembed, meta_only, unchanged = [], [], [], []
    for doc_id, item in by_id.items():
        known = current.get(doc_id)
        meta = metadata_payload(item)
        if known is None:
            added.append(doc_id)
        elif known.content_hash != content_hash(item, config):
            reembed.append(doc_id)
        elif known.meta_hash != meta_hash(meta):
            meta_only.append(doc_id)
        else:
            unchanged.append(doc_id)
    deleted = sorted(set(current) - set(by_id))

    to_embed = [by_id[d] for d in (*added, *reembed)]
    texts = [chunk.embed_text for item in to_embed for chunk in item.chunks]
    report = SyncReport(
        added=tuple(added),
        reembedded=tuple(reembed),
        metadata_updated=tuple(meta_only),
        unchanged=tuple(unchanged),
        deleted=tuple(deleted),
        texts_embedded=len(texts),
        chunks_written=len(texts),
        dry_run=dry_run,
    )
    if dry_run:
        return report

    # 1. Access changes and removals first: they are cheap, and a revoked permission or a
    #    deleted document must take effect even if embedding fails later in this run.
    for doc_id in meta_only:
        meta = metadata_payload(by_id[doc_id])
        store.update_metadata(doc_id, {**meta, "meta_hash": meta_hash(meta)})
    store.delete_documents(deleted)

    # 2. Embed everything new or changed in one go, so a failure here changes nothing.
    vectors = embedder.embed_documents(texts) if texts else []

    # 3. Write the new chunks, then remove stale ones from the same document (never the
    #    other way round, so a document is never briefly missing from the index).
    cursor = 0
    for item in to_embed:
        doc_id = item.parent.parent_id
        meta = metadata_payload(item)
        hashes = {"content_hash": content_hash(item, config), "meta_hash": meta_hash(meta)}
        points = []
        for chunk in item.chunks:
            points.append(_point(chunk, item, vectors[cursor], sparse, hashes, embedder.model_name))
            cursor += 1
        store.upsert(points)
        new_ids = {point.id for point in points}
        stale = (
            [pid for pid in current[doc_id].point_ids if pid not in new_ids]
            if doc_id in current
            else []
        )
        store.delete_points(stale)
    return report
