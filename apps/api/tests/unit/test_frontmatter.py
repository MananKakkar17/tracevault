"""The loader must reject anything it cannot fully trust (fail closed)."""

from pathlib import Path

import pytest

from tracevault.ingestion.frontmatter import InvalidDocumentError, load_corpus, load_document
from tracevault.policy.models import AccessLevel

GOOD = {
    "doc_id": "HR-001",
    "title": "Leave Policy",
    "department": "hr",
    "access_level": "all_staff",
    "version": "3",
    "status": "current",
    "effective_date": "2026-04-01",
    "owner": "HR Operations",
}


def write(
    tmp_path: Path, name: str, overrides: dict | None = None, drop=(), body="# Title\n\nText.\n"
):
    fields = {**GOOD, **(overrides or {})}
    lines = [f"{key}: {value}" for key, value in fields.items() if key not in drop]
    path = tmp_path / name
    path.write_text("---\n" + "\n".join(lines) + "\n---\n" + body, encoding="utf-8")
    return path


def test_a_valid_document_loads(tmp_path):
    doc = load_document(write(tmp_path, "ok.md"))
    assert doc.meta.doc_id == "HR-001"
    assert doc.meta.access_level is AccessLevel.ALL_STAFF
    assert doc.meta.version == 3
    assert doc.body.startswith("# Title")


def test_hash_is_stable_changes_with_content_and_ignores_line_endings(tmp_path):
    path = write(tmp_path, "ok.md")
    first = load_document(path).doc_hash
    assert len(first) == 64
    assert load_document(path).doc_hash == first

    # write_text on Windows already used CRLF, so build both variants from clean LF bytes.
    unix_bytes = path.read_bytes().replace(b"\r\n", b"\n")
    unix = tmp_path / "unix.md"
    unix.write_bytes(unix_bytes)
    windows = tmp_path / "windows.md"
    windows.write_bytes(unix_bytes.replace(b"\n", b"\r\n"))
    assert b"\r\r" not in windows.read_bytes()
    assert load_document(unix).doc_hash == first
    assert load_document(windows).doc_hash == first

    changed = write(tmp_path, "changed.md", body="# Title\n\nDifferent text.\n")
    assert load_document(changed).doc_hash != first


def test_missing_access_level_is_rejected(tmp_path):
    with pytest.raises(InvalidDocumentError, match="access_level"):
        load_document(write(tmp_path, "a.md", drop=("access_level",)))


@pytest.mark.parametrize("level", ["top_secret", "ADMIN_ONLY", "everyone"])
def test_unknown_access_level_is_rejected(tmp_path, level):
    with pytest.raises(InvalidDocumentError, match="unknown access_level"):
        load_document(write(tmp_path, "b.md", {"access_level": level}))


def test_empty_access_level_is_rejected(tmp_path):
    with pytest.raises(InvalidDocumentError, match="access_level"):
        load_document(write(tmp_path, "c.md", {"access_level": '""'}))


def test_file_without_front_matter_is_rejected(tmp_path):
    path = tmp_path / "plain.md"
    path.write_text("# Just markdown\n\nNo metadata here.\n", encoding="utf-8")
    with pytest.raises(InvalidDocumentError, match="front matter"):
        load_document(path)


def test_unknown_department_is_rejected(tmp_path):
    with pytest.raises(InvalidDocumentError, match="unknown department"):
        load_document(write(tmp_path, "d.md", {"department": "marketing"}))


def test_misspelled_field_is_rejected(tmp_path):
    path = write(tmp_path, "e.md", {"acces_level": "all_staff"})
    with pytest.raises(InvalidDocumentError, match="unknown field"):
        load_document(path)


def test_bad_doc_id_is_rejected(tmp_path):
    with pytest.raises(InvalidDocumentError, match="doc_id"):
        load_document(write(tmp_path, "f.md", {"doc_id": "leave-policy"}))


def test_superseded_document_must_name_its_replacement(tmp_path):
    with pytest.raises(InvalidDocumentError, match="superseded_by"):
        load_document(write(tmp_path, "g.md", {"status": "superseded"}))


def test_empty_body_is_rejected(tmp_path):
    with pytest.raises(InvalidDocumentError, match="body is empty"):
        load_document(write(tmp_path, "h.md", body="\n   \n"))


def test_duplicate_doc_ids_are_rejected(tmp_path):
    write(tmp_path, "one.md")
    write(tmp_path, "two.md")
    with pytest.raises(InvalidDocumentError, match="already used"):
        load_corpus(tmp_path)


def test_superseded_by_must_point_to_an_existing_current_document(tmp_path):
    write(tmp_path, "old.md", {"status": "superseded", "superseded_by": "HR-099"})
    with pytest.raises(InvalidDocumentError, match="does not exist"):
        load_corpus(tmp_path)


def test_a_replacement_chain_that_agrees_loads(tmp_path):
    write(
        tmp_path, "old.md", {"doc_id": "HR-002", "status": "superseded", "superseded_by": "HR-001"}
    )
    write(tmp_path, "new.md", {"supersedes": "HR-002"})
    assert {doc.meta.doc_id for doc in load_corpus(tmp_path)} == {"HR-001", "HR-002"}


def test_one_sided_supersedes_is_rejected(tmp_path):
    write(tmp_path, "new.md", {"supersedes": "HR-002"})
    with pytest.raises(InvalidDocumentError, match="not reciprocated"):
        load_corpus(tmp_path)
