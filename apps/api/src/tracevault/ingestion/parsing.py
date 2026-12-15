"""Turn Markdown, Word or PDF files into Markdown text.

Docling reads the page layout, so tables stay tables instead of becoming a line
of numbers. It pulls in PyTorch and large models, so it lives in the optional
`ingest` dependency group and is imported only when a PDF or Word file is
parsed. The small deployed API never needs it: ingestion runs on a laptop.
"""

from functools import lru_cache
from pathlib import Path

MARKDOWN_SUFFIXES = frozenset({".md"})
DOCLING_SUFFIXES = frozenset({".pdf", ".docx"})


class UnsupportedFileError(ValueError):
    """The file type cannot be parsed."""


@lru_cache(maxsize=1)
def _converter():  # type: ignore[no-untyped-def]
    # Imported here on purpose: loading Docling takes seconds and gigabytes.
    from docling.document_converter import DocumentConverter

    return DocumentConverter()


def markdown_from_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in MARKDOWN_SUFFIXES:
        return path.read_text(encoding="utf-8")
    if suffix in DOCLING_SUFFIXES:
        result = _converter().convert(str(path))
        return result.document.export_to_markdown()
    raise UnsupportedFileError(f"{path.name}: cannot parse '{suffix}' files")
