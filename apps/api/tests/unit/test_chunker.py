"""The chunker must respect structure: sections, tables, sentences and size limits."""

import uuid
from pathlib import Path

import pytest
import yaml

from tracevault.ingestion.blocks import is_table_separator, parse_blocks, table_rows
from tracevault.ingestion.chunker import (
    DEFAULT_CONFIG,
    ChunkingConfig,
    build_chunk_drafts,
    chunk_corpus,
    chunk_document,
    estimate_tokens,
)
from tracevault.ingestion.frontmatter import load_document

REPO = Path(__file__).resolve().parents[4]
CORPUS = REPO / "data" / "corpus"
SMALL = ChunkingConfig(min_child_tokens=20, max_child_tokens=100)


def numbered(prefix: str, count: int) -> str:
    """Distinct words, so tests can tell pieces apart."""
    return " ".join(f"{prefix}w{n}" for n in range(count))


# ------------------------------------------------------------------ the block reader
def test_blocks_are_recognised():
    text = (
        "# Title\n\nA paragraph\nover two lines.\n\n- one\n- two\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n```\ncode\n```\n"
    )
    assert [block.kind for block in parse_blocks(text)] == [
        "heading",
        "paragraph",
        "list",
        "table",
        "code",
    ]


def test_table_rows_skip_the_separator_row():
    table = parse_blocks("| Level | Max |\n|---|---|\n| L1 | 8 |\n| L2 | 13 |\n")[0]
    assert table_rows(table) == [["Level", "Max"], ["L1", "8"], ["L2", "13"]]
    assert is_table_separator("| --- | :---: |")


# ------------------------------------------------------------------ chunking rules
def test_config_must_be_sensible():
    with pytest.raises(ValueError):
        ChunkingConfig(min_child_tokens=100, max_child_tokens=50)


def test_a_section_that_fits_is_one_chunk_with_its_heading():
    drafts = build_chunk_drafts(f"# Title\n\n## Alpha\n{numbered('a', 30)}\n", SMALL)
    assert len(drafts) == 1
    assert drafts[0].text.startswith("## Alpha\n")
    assert "# Title" not in drafts[0].text.replace("## ", "")


def test_tiny_sections_are_merged_and_keep_their_headings():
    body = "# T\n\n## One\nshort text\n\n## Two\nmore short text\n"
    drafts = build_chunk_drafts(body, SMALL)
    assert len(drafts) == 1
    assert drafts[0].headings == ("One", "Two")
    assert "## One" in drafts[0].text and "## Two" in drafts[0].text


def test_merging_never_exceeds_the_maximum():
    body = "# T\n\n" + "".join(f"## S{n}\n{numbered(f's{n}', 9)}\n\n" for n in range(12))
    drafts = build_chunk_drafts(body, SMALL)
    assert 1 < len(drafts) < 12
    assert all(estimate_tokens(draft.text) <= SMALL.max_child_tokens for draft in drafts)


def test_a_big_section_splits_between_paragraphs_never_inside_one():
    paragraphs = [numbered(f"p{n}", 20) for n in range(6)]
    body = "# T\n\n## Big\n" + "\n\n".join(paragraphs) + "\n"
    drafts = build_chunk_drafts(body, SMALL)
    assert len(drafts) >= 2
    assert drafts[1].text.startswith("## Big (continued)")
    assert all(estimate_tokens(draft.text) <= SMALL.max_child_tokens for draft in drafts)
    joined = "\n".join(draft.text for draft in drafts)
    assert all(paragraph in joined for paragraph in paragraphs)


def test_a_table_that_fits_stays_whole():
    table = "| Type | Days |\n|---|---|\n| Annual | 24 |\n| Sick | 12 |\n| Casual | 8 |"
    drafts = build_chunk_drafts(f"# T\n\n## Leave\nSome intro text here.\n\n{table}\n", SMALL)
    assert len(drafts) == 1
    assert table in drafts[0].text


def test_an_oversized_table_splits_by_rows_and_repeats_its_header():
    rows = [f"| row{n:02d} | value{n:02d} |" for n in range(30)]
    table = "\n".join(["| Name | Value |", "|---|---|", *rows])
    drafts = build_chunk_drafts(f"# T\n\n## Data\n{table}\n", SMALL)
    assert len(drafts) >= 2
    seen = []
    for draft in drafts:
        assert "| Name | Value |\n|---|---|" in draft.text, "every piece repeats the header"
        assert estimate_tokens(draft.text) <= SMALL.max_child_tokens
        for block in parse_blocks(draft.text):
            if block.kind == "table":
                seen += [row[0] for row in table_rows(block)[1:]]
    assert seen == [f"row{n:02d}" for n in range(30)], "each row appears exactly once, in order"


def test_a_long_paragraph_splits_at_sentence_ends():
    sentences = [f"Sentence number {n} is here." for n in range(20)]
    drafts = build_chunk_drafts("# T\n\n## Long\n" + " ".join(sentences) + "\n", SMALL)
    assert len(drafts) >= 2
    body_text = " ".join(draft.text.split("\n\n", 1)[1] for draft in drafts)
    assert all(sentence in body_text for sentence in sentences)
    assert all(draft.text.rstrip().endswith(".") for draft in drafts)


def test_content_before_the_first_section_gets_an_introduction_heading():
    drafts = build_chunk_drafts("# T\n\nOpening words before any section.\n\n## A\nBody.\n", SMALL)
    assert drafts[0].headings[0] == "Introduction"


# ------------------------------------------------------------------ chunk objects
def make_document(tmp_path: Path, name: str = "doc.md", body: str | None = None):
    body = body or f"# Leave Policy\n\n## Parental leave\n{numbered('p', 40)}\n"
    path = tmp_path / name
    path.write_text(
        "---\ndoc_id: HR-001\ntitle: Leave Policy\ndepartment: hr\naccess_level: department\n"
        "version: 3\nstatus: current\neffective_date: 2026-04-01\nowner: HR\n---\n" + body,
        encoding="utf-8",
    )
    return load_document(path)


def test_chunks_carry_ids_metadata_and_context(tmp_path):
    doc = make_document(tmp_path)
    result = chunk_document(doc, SMALL, source_root=tmp_path)
    chunk = result.chunks[0]
    assert chunk.chunk_id == "HR-001:000"
    assert chunk.parent_id == "HR-001"
    assert str(uuid.UUID(chunk.point_id)) == chunk.point_id
    assert chunk.embed_text.startswith("Leave Policy > Parental leave\n\n")
    assert (chunk.department, chunk.access_level, chunk.status) == ("hr", "department", "current")
    assert chunk.source_file == "doc.md"
    assert chunk.doc_hash == doc.doc_hash
    assert result.parent.text == doc.body


def test_ids_are_stable_across_runs(tmp_path):
    doc = make_document(tmp_path)
    first = chunk_document(doc, SMALL).chunks
    second = chunk_document(doc, SMALL).chunks
    assert [c.point_id for c in first] == [c.point_id for c in second]


def test_a_document_with_no_content_is_rejected(tmp_path):
    doc = make_document(tmp_path, body="# Leave Policy\n\n## Empty section\n")
    with pytest.raises(ValueError, match="no content"):
        chunk_document(doc, SMALL)


# ------------------------------------------------------------------ the real corpus
@pytest.fixture(scope="module")
def chunked():
    return chunk_corpus(CORPUS)


def test_every_document_is_chunked_with_unique_ids(chunked):
    assert len(chunked) >= 45
    chunk_ids = [c.chunk_id for item in chunked for c in item.chunks]
    point_ids = [c.point_id for item in chunked for c in item.chunks]
    assert len(set(chunk_ids)) == len(chunk_ids)
    assert len(set(point_ids)) == len(point_ids)


def test_no_chunk_is_over_the_size_limit_and_parents_fit_the_model(chunked):
    for item in chunked:
        assert item.parent.token_estimate <= 1000, item.parent.parent_id
        for chunk in item.chunks:
            assert chunk.token_estimate <= DEFAULT_CONFIG.max_child_tokens, chunk.chunk_id


def test_most_chunks_are_a_useful_size(chunked):
    sizes = [c.token_estimate for item in chunked for c in item.chunks]
    big_enough = sum(size >= DEFAULT_CONFIG.min_child_tokens for size in sizes)
    assert big_enough / len(sizes) >= 0.8, f"only {big_enough} of {len(sizes)} are big enough"


def test_every_table_in_every_chunk_is_complete_and_no_row_is_lost_or_duplicated(chunked):
    for item in chunked:
        original = [
            tuple(row)
            for block in parse_blocks(item.parent.text)
            if block.kind == "table"
            for row in table_rows(block)[1:]
        ]
        in_chunks = []
        for chunk in item.chunks:
            for block in parse_blocks(chunk.text):
                if block.kind == "table":
                    assert is_table_separator(block.lines[1]), f"{chunk.chunk_id}: headless table"
                    in_chunks += [tuple(row) for row in table_rows(block)[1:]]
        assert sorted(in_chunks) == sorted(original), item.parent.parent_id


def test_every_exact_code_can_be_found_in_the_chunks_of_its_own_document(chunked):
    traps = yaml.safe_load((REPO / "data" / "corpus_traps.yaml").read_text(encoding="utf-8"))
    searchable = {
        item.parent.parent_id: " ".join(c.embed_text for c in item.chunks) for item in chunked
    }
    for lookup in traps["exact_code_lookups"]:
        assert lookup["code"] in searchable[lookup["doc"]], f"{lookup['code']} lost by the chunker"


def test_a_document_heading_with_a_code_is_kept_in_the_context_header(tmp_path):
    body = "# Password Standard (SEC-STD-204)\n\n## Rules\nUse long passwords.\n"
    chunk = chunk_document(make_document(tmp_path, body=body), SMALL).chunks[0]
    assert chunk.embed_text.startswith("Password Standard (SEC-STD-204) > Rules")


def test_line_endings_do_not_change_the_text_or_hash(tmp_path):
    unix = make_document(tmp_path, "unix.md")
    windows_path = tmp_path / "windows.md"
    windows_path.write_bytes(
        (tmp_path / "unix.md").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    )
    windows = load_document(windows_path)
    assert windows.body == unix.body and windows.doc_hash == unix.doc_hash


def test_chunking_the_corpus_twice_gives_identical_ids(chunked):
    again = chunk_corpus(CORPUS)
    assert [c.point_id for i in chunked for c in i.chunks] == [
        c.point_id for i in again for c in i.chunks
    ]
