"""Command line for the index.

uv run python -m tracevault.indexing.cli sync            (index the corpus)
uv run python -m tracevault.indexing.cli sync --dry-run  (show what would change)
uv run python -m tracevault.indexing.cli status          (what is in the index)
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError
from qdrant_client import models

from tracevault.core.settings import Settings, get_settings
from tracevault.indexing.embeddings import (
    EmbeddingError,
    EmbeddingProvider,
    FakeEmbedder,
    LocalEmbedder,
)
from tracevault.indexing.sparse import SparseEncoder
from tracevault.indexing.store import (
    ChunkStore,
    StoreError,
    collection_name,
    make_client,
    make_embedded_client,
)
from tracevault.indexing.sync import sync_corpus
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.ingestion.frontmatter import InvalidDocumentError


def build_embedder(provider: str, settings: Settings) -> EmbeddingProvider:
    if provider == "fake":
        return FakeEmbedder()
    return LocalEmbedder(
        settings.local_embedding_model,
        settings.local_embedding_dimensions,
        cache_dir=settings.model_cache_dir,
    )


def build_store(settings: Settings, embedder: EmbeddingProvider) -> ChunkStore:
    name = collection_name(settings.collection_prefix, embedder.model_name)
    if settings.embedded_index:
        return ChunkStore(make_embedded_client(), name, embedder.dimensions)
    if settings.qdrant_api_key is None:
        raise StoreError("QDRANT_API_KEY is missing (or set EMBEDDED_INDEX=true)")
    client = make_client(settings.qdrant_url, settings.qdrant_api_key.get_secret_value())
    return ChunkStore(client, name, embedder.dimensions)


def fill_embedded(store: ChunkStore, embedder: EmbeddingProvider) -> None:
    """Build the in-process index from the documents in this project."""
    sync_corpus(DEFAULT_ROOT, store, embedder, SparseEncoder())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-index")
    parser.add_argument("command", choices=["sync", "status"])
    parser.add_argument("--corpus", type=Path, default=DEFAULT_ROOT)
    parser.add_argument(
        "--provider",
        choices=["local", "fake"],
        default="local",
        help="local = the real free model (default); fake = fast, for trying the pipeline",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
        if settings.embedded_index:
            print("EMBEDDED_INDEX is on: the index is rebuilt at every start, nothing to sync.")
            return 2
        embedder = build_embedder(args.provider, settings)
        store = build_store(settings, embedder)
        if args.command == "sync":
            report = sync_corpus(
                args.corpus, store, embedder, SparseEncoder(), dry_run=args.dry_run
            )
            print(f"collection: {store.collection}")
            print(report.summary())
            return 0
        if not store.exists():
            print(f"collection {store.collection} does not exist yet; run: sync")
            return 0
        state = store.state()
        levels = Counter()
        for level in ("all_staff", "department", "managers", "admin_only"):
            condition = models.FieldCondition(
                key="access_level", match=models.MatchValue(value=level)
            )
            levels[level] = len(store.doc_ids_matching(models.Filter(must=[condition])))
        print(f"collection: {store.collection}")
        print(f"documents: {len(state)} | chunks: {store.count()}")
        print("documents by access level:", dict(levels))
        return 0
    except ValidationError:
        print("Settings are incomplete: check QDRANT_API_KEY in .env", file=sys.stderr)
    except (EmbeddingError, StoreError, InvalidDocumentError) as exc:
        print(f"error: {exc}", file=sys.stderr)
    except OSError as exc:
        print(f"error: could not reach Qdrant ({exc})", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
