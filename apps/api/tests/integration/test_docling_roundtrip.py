"""Render real Word and PDF files, parse them with Docling, and compare the tables.

Slow, and the first run downloads Docling's models, so it is skipped by default:
    uv run pytest -m docling
"""

from pathlib import Path

import pytest

from tracevault.devtools.renderers import render_docx, render_pdf
from tracevault.ingestion.blocks import parse_blocks, table_rows
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.ingestion.parsing import markdown_from_file

pytestmark = pytest.mark.docling

CORPUS = Path(__file__).resolve().parents[4] / "data" / "corpus"
SAMPLES = ["HR-001", "HR-007", "SEC-005", "FIN-001"]
RENDERERS = {"docx": render_docx, "pdf": render_pdf}


def clean(cell: str) -> str:
    """Docling keeps bold as **text**; the words and numbers are what must survive."""
    return " ".join(cell.replace("**", "").split())


def tables(markdown: str) -> list[list[list[str]]]:
    return [
        [[clean(cell) for cell in row] for row in table_rows(block)]
        for block in parse_blocks(markdown)
        if block.kind == "table"
    ]


@pytest.fixture(scope="module")
def documents():
    return {doc.meta.doc_id: doc for doc in load_corpus(CORPUS)}


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("doc_id", SAMPLES)
def test_tables_and_headings_survive_parsing(tmp_path, documents, doc_id, fmt):
    body = documents[doc_id].body
    file = tmp_path / f"{doc_id}.{fmt}"
    RENDERERS[fmt](body, file)

    parsed = markdown_from_file(file)

    assert tables(parsed) == tables(body), f"table changed after parsing {fmt}"
    for block in parse_blocks(body):
        if block.kind == "heading":
            assert block.heading_text.lower() in parsed.lower()
