"""Structure-aware, parent-child chunking.

Children are what we embed and search: whole `##` sections, merged when tiny and
split at natural boundaries when too big. A table is never cut through a row's
middle, and a split table repeats its header row.

The parent is the whole document, so when a small chunk matches, the model can
be handed the full document around it ("small to big").
"""

import math
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from tracevault.ingestion.blocks import Block, is_table_separator, parse_blocks
from tracevault.ingestion.frontmatter import LoadedDocument, load_corpus
from tracevault.policy.models import AccessLevel

# Fixed namespace: the same chunk id always maps to the same point id.
POINT_ID_NAMESPACE = uuid.UUID("6f0f8f0e-3b8f-4a64-9a43-3c1d5f0a7e11")
_HEADING_OVERHEAD_TOKENS = 20  # room for the "## Heading (continued)" line


@dataclass(frozen=True)
class ChunkingConfig:
    min_child_tokens: int = 60
    max_child_tokens: int = 320

    def __post_init__(self) -> None:
        if not 0 < self.min_child_tokens < self.max_child_tokens:
            raise ValueError("need 0 < min_child_tokens < max_child_tokens")


DEFAULT_CONFIG = ChunkingConfig()


def estimate_tokens(text: str) -> int:
    """Cheap estimate (about 4 characters per token); real limits are far above our sizes."""
    return max(1, math.ceil(len(text) / 4))


@dataclass(frozen=True)
class ChunkDraft:
    headings: tuple[str, ...]  # section headings contained in this chunk
    text: str  # chunk text, including its "## Heading" line(s)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str  # readable, used in citations: HR-001:003
    point_id: str  # stable UUID, used as the vector database id
    doc_id: str
    parent_id: str  # the document this chunk belongs to
    index: int
    text: str
    embed_text: str  # text with "Title > Section" context in front, used for embedding
    section_header: str
    token_estimate: int
    title: str
    department: str
    access_level: AccessLevel
    version: int
    status: str
    effective_date: str
    source_file: str
    doc_hash: str
    page_number: int | None = None


@dataclass(frozen=True)
class Parent:
    parent_id: str
    text: str
    token_estimate: int
    title: str
    department: str
    access_level: AccessLevel
    version: int
    status: str
    source_file: str
    doc_hash: str


@dataclass(frozen=True)
class ChunkedDocument:
    parent: Parent
    chunks: tuple[Chunk, ...]


@dataclass
class _Section:
    heading: str
    blocks: list[Block]


def _sections(blocks: list[Block]) -> list[_Section]:
    sections: list[_Section] = []
    current: _Section | None = None
    for block in blocks:
        if block.kind == "heading" and block.level == 1:
            continue  # the document title: added from metadata instead
        if block.kind == "heading" and block.level == 2:
            current = _Section(block.heading_text, [])
            sections.append(current)
            continue
        if current is None:
            current = _Section("Introduction", [])
            sections.append(current)
        current.blocks.append(block)
    return [section for section in sections if section.blocks]


def _pack_lines(lines: list[str], limit: int) -> list[str]:
    pieces: list[str] = []
    current: list[str] = []
    for line in lines:
        if current and estimate_tokens("\n".join([*current, line])) > limit:
            pieces.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        pieces.append("\n".join(current))
    return pieces


def _split_table(block: Block, limit: int) -> list[str]:
    lines = list(block.lines)
    has_separator = len(lines) > 1 and is_table_separator(lines[1])
    header = lines[:2] if has_separator else lines[:1]
    pieces = []
    for group in _pack_lines(lines[len(header) :], limit - estimate_tokens("\n".join(header))):
        pieces.append("\n".join([*header, group]))
    return pieces or ["\n".join(lines)]


def _units(block: Block, limit: int) -> list[str]:
    """One block as text pieces that each fit within `limit` (when it can be split)."""
    if estimate_tokens(block.text) <= limit:
        return [block.text]
    if block.kind == "table":
        return _split_table(block, limit)
    if block.kind == "list":
        return _pack_lines(list(block.lines), limit)
    if block.kind == "paragraph":
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(block.lines))
        return [piece.replace("\n", " ") for piece in _pack_lines(sentences, limit)]
    return [block.text]  # code and headings stay whole


def _heading_line(heading: str, continued: bool) -> str:
    return f"## {heading} (continued)" if continued else f"## {heading}"


def _pack_section(heading: str, units: list[str], config: ChunkingConfig) -> list[str]:
    texts: list[str] = []
    parts: list[str] = []
    for unit in units:
        candidate = "\n\n".join([_heading_line(heading, bool(texts)), *parts, unit])
        if parts and estimate_tokens(candidate) > config.max_child_tokens:
            texts.append("\n\n".join([_heading_line(heading, bool(texts)), *parts]))
            parts = []
        parts.append(unit)
    if parts:
        texts.append("\n\n".join([_heading_line(heading, bool(texts)), *parts]))
    return texts


def _merge_small(drafts: list[ChunkDraft], config: ChunkingConfig) -> list[ChunkDraft]:
    merged: list[ChunkDraft] = []
    for draft in drafts:
        if merged:
            previous = merged[-1]
            combined = previous.text + "\n\n" + draft.text
            either_small = (
                estimate_tokens(previous.text) < config.min_child_tokens
                or estimate_tokens(draft.text) < config.min_child_tokens
            )
            if either_small and estimate_tokens(combined) <= config.max_child_tokens:
                headings = previous.headings
                if draft.headings[0] not in headings:
                    headings = (*headings, draft.headings[0])
                merged[-1] = ChunkDraft(headings, combined)
                continue
        merged.append(draft)
    return merged


def build_chunk_drafts(body: str, config: ChunkingConfig = DEFAULT_CONFIG) -> list[ChunkDraft]:
    """Split a Markdown body into chunk texts. Pure function: no metadata, no I/O."""
    limit = config.max_child_tokens - _HEADING_OVERHEAD_TOKENS
    drafts: list[ChunkDraft] = []
    for section in _sections(parse_blocks(body)):
        units = [unit for block in section.blocks for unit in _units(block, limit)]
        for text in _pack_section(section.heading, units, config):
            drafts.append(ChunkDraft((section.heading,), text))
    return _merge_small(drafts, config)


def _document_heading(body: str) -> str | None:
    for block in parse_blocks(body):
        if block.kind == "heading" and block.level == 1:
            return block.heading_text
    return None


def chunk_document(
    doc: LoadedDocument,
    config: ChunkingConfig = DEFAULT_CONFIG,
    source_root: Path | None = None,
) -> ChunkedDocument:
    meta = doc.meta
    drafts = build_chunk_drafts(doc.body, config)
    # The document's own "# Heading" can carry a code, e.g. "(SEC-STD-204)", that the short
    # front-matter title lacks. Use it for the context header so the code stays searchable.
    document_heading = _document_heading(doc.body) or meta.title
    if not drafts:
        raise ValueError(f"{meta.doc_id}: the document has no content to chunk")
    source_file = doc.path.relative_to(source_root).as_posix() if source_root else doc.path.name

    chunks = []
    for index, draft in enumerate(drafts):
        chunk_id = f"{meta.doc_id}:{index:03d}"
        section_header = " | ".join(draft.headings)
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                point_id=str(uuid.uuid5(POINT_ID_NAMESPACE, chunk_id)),
                doc_id=meta.doc_id,
                parent_id=meta.doc_id,
                index=index,
                text=draft.text,
                embed_text=f"{document_heading} > {section_header}\n\n{draft.text}",
                section_header=section_header,
                token_estimate=estimate_tokens(draft.text),
                title=meta.title,
                department=meta.department,
                access_level=meta.access_level,
                version=meta.version,
                status=meta.status,
                effective_date=meta.effective_date.isoformat(),
                source_file=source_file,
                doc_hash=doc.doc_hash,
            )
        )
    parent = Parent(
        parent_id=meta.doc_id,
        text=doc.body,
        token_estimate=estimate_tokens(doc.body),
        title=meta.title,
        department=meta.department,
        access_level=meta.access_level,
        version=meta.version,
        status=meta.status,
        source_file=source_file,
        doc_hash=doc.doc_hash,
    )
    return ChunkedDocument(parent=parent, chunks=tuple(chunks))


def chunk_corpus(root: Path, config: ChunkingConfig = DEFAULT_CONFIG) -> list[ChunkedDocument]:
    return [chunk_document(doc, config, source_root=root) for doc in load_corpus(root)]
