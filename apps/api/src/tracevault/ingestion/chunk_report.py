"""Print how the corpus gets chunked.  Run:  uv run python -m tracevault.ingestion.chunk_report"""

import statistics
import sys
from pathlib import Path

from tracevault.ingestion.blocks import parse_blocks
from tracevault.ingestion.chunker import DEFAULT_CONFIG, chunk_corpus

DEFAULT_ROOT = Path(__file__).resolve().parents[5] / "data" / "corpus"


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else DEFAULT_ROOT
    chunked = chunk_corpus(root)
    chunks = [chunk for item in chunked for chunk in item.chunks]
    sizes = [chunk.token_estimate for chunk in chunks]
    parents = [item.parent.token_estimate for item in chunked]

    cfg = DEFAULT_CONFIG
    print(f"settings: min {cfg.min_child_tokens}, max {cfg.max_child_tokens} tokens")
    average = len(chunks) / len(chunked)
    print(f"documents: {len(chunked)}   chunks: {len(chunks)}   (avg {average:.1f} per document)")
    print(
        f"chunk tokens: min {min(sizes)}, median {statistics.median(sizes):.0f}, "
        f"mean {statistics.mean(sizes):.0f}, max {max(sizes)}"
    )
    print(
        f"parent tokens (whole document): median {statistics.median(parents):.0f}, "
        f"max {max(parents)}"
    )

    buckets = [(0, 59), (60, 120), (121, 200), (201, 320)]
    print("\nchunk size distribution (estimated tokens):")
    for low, high in buckets:
        count = sum(low <= size <= high for size in sizes)
        print(f"  {low:>3}-{high:<3} {'#' * count} {count}")

    with_tables = sum(
        any(block.kind == "table" for block in parse_blocks(chunk.text)) for chunk in chunks
    )
    print(f"\nchunks that contain a table: {with_tables}")

    print("\nchunks per document (most first):")
    for item in sorted(chunked, key=lambda i: len(i.chunks), reverse=True)[:6]:
        headers = "; ".join(chunk.section_header for chunk in item.chunks)
        print(f"  {item.parent.parent_id:8} {len(item.chunks)} chunks  {headers[:80]}")


if __name__ == "__main__":
    main()
