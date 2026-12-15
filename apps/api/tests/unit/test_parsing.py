"""The parser entry point: Markdown passes through, unknown types are refused."""

import pytest

from tracevault.ingestion.parsing import UnsupportedFileError, markdown_from_file


def test_markdown_files_are_read_as_they_are(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("# Title\n\nText.\n", encoding="utf-8")
    assert markdown_from_file(path) == "# Title\n\nText.\n"


@pytest.mark.parametrize("name", ["notes.txt", "sheet.xlsx", "image.png"])
def test_unknown_file_types_are_refused(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"data")
    with pytest.raises(UnsupportedFileError, match="cannot parse"):
        markdown_from_file(path)
