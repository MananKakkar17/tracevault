"""Load a policy document: YAML front matter followed by a Markdown body.

Fail closed (ADR 0001): a document whose metadata is missing, malformed or
unknown is rejected with InvalidDocumentError. Nothing unverified is indexed.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from tracevault.policy.models import COMPANY_WIDE, DEPARTMENTS, AccessLevel


class InvalidDocumentError(ValueError):
    """The document cannot be trusted enough to be indexed."""


DOC_ID_PATTERN = re.compile(r"^[A-Z]{2,4}-\d{3}$")
STATUSES = frozenset({"current", "superseded"})
REQUIRED_FIELDS = (
    "doc_id",
    "title",
    "department",
    "access_level",
    "version",
    "status",
    "effective_date",
    "owner",
)
OPTIONAL_FIELDS = ("supersedes", "superseded_by")
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.DOTALL)


@dataclass(frozen=True)
class DocumentMeta:
    doc_id: str
    title: str
    department: str  # owning department, or COMPANY_WIDE
    access_level: AccessLevel
    version: int
    status: str  # "current" or "superseded"
    effective_date: date
    owner: str
    supersedes: str | None = None
    superseded_by: str | None = None


@dataclass(frozen=True)
class LoadedDocument:
    meta: DocumentMeta
    body: str
    path: Path
    doc_hash: str  # SHA-256 of the file text; unchanged hash means "skip re-indexing"


def _fail(path: Path, message: str) -> InvalidDocumentError:
    return InvalidDocumentError(f"{path.name}: {message}")


def _split(path: Path, text: str) -> tuple[dict[str, Any], str]:
    match = _FRONT_MATTER.match(text)
    if match is None:
        raise _fail(path, "no front matter block (file must start with '---')")
    try:
        raw = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise _fail(path, f"front matter is not valid YAML ({exc})") from exc
    if not isinstance(raw, dict):
        raise _fail(path, "front matter must be a set of 'key: value' lines")
    return raw, match.group(2)


def _text(path: Path, raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _fail(path, f"'{key}' is missing or empty")
    return value.strip()


def _parse_meta(path: Path, raw: dict[str, Any]) -> DocumentMeta:
    unknown = set(raw) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS)
    if unknown:
        raise _fail(path, f"unknown field(s): {', '.join(sorted(unknown))}")
    missing = [key for key in REQUIRED_FIELDS if raw.get(key) is None]
    if missing:
        raise _fail(path, f"missing field(s): {', '.join(missing)}")

    doc_id = _text(path, raw, "doc_id")
    if not DOC_ID_PATTERN.match(doc_id):
        raise _fail(path, f"doc_id '{doc_id}' must look like HR-001")

    department = _text(path, raw, "department")
    if department != COMPANY_WIDE and department not in DEPARTMENTS:
        raise _fail(path, f"unknown department '{department}'")

    level_text = _text(path, raw, "access_level")
    try:
        access_level = AccessLevel(level_text)
    except ValueError:
        raise _fail(path, f"unknown access_level '{level_text}'") from None

    version = raw["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise _fail(path, "'version' must be a whole number, 1 or higher")

    status = _text(path, raw, "status")
    if status not in STATUSES:
        raise _fail(path, f"status must be one of {sorted(STATUSES)}")

    effective = raw["effective_date"]
    if isinstance(effective, str):
        try:
            effective = date.fromisoformat(effective)
        except ValueError:
            raise _fail(path, "effective_date must look like 2026-04-01") from None
    if not isinstance(effective, date):
        raise _fail(path, "effective_date must look like 2026-04-01")

    supersedes = raw.get("supersedes")
    superseded_by = raw.get("superseded_by")
    if status == "superseded" and not superseded_by:
        raise _fail(path, "a superseded document must name 'superseded_by'")
    if status == "current" and superseded_by:
        raise _fail(path, "a current document cannot have 'superseded_by'")

    return DocumentMeta(
        doc_id=doc_id,
        title=_text(path, raw, "title"),
        department=department,
        access_level=access_level,
        version=version,
        status=status,
        effective_date=effective,
        owner=_text(path, raw, "owner"),
        supersedes=str(supersedes) if supersedes else None,
        superseded_by=str(superseded_by) if superseded_by else None,
    )


def load_document(path: Path) -> LoadedDocument:
    """Read one file and return its validated metadata and Markdown body."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(path, "file is not valid UTF-8") from exc
    # Normalise line endings up front: an editor or git switching a file between Windows
    # (CRLF) and Linux (LF) must not change the body, the hash or trigger a re-index.
    text = text.replace("\r\n", "\n")
    raw, body = _split(path, text)
    meta = _parse_meta(path, raw)
    if not body.strip():
        raise _fail(path, "document body is empty")
    doc_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return LoadedDocument(meta=meta, body=body.strip() + "\n", path=path, doc_hash=doc_hash)


def load_corpus(root: Path) -> list[LoadedDocument]:
    """Load every .md file under `root` and check the documents agree with each other."""
    documents = [load_document(path) for path in sorted(root.rglob("*.md"))]

    by_id: dict[str, LoadedDocument] = {}
    for doc in documents:
        if doc.meta.doc_id in by_id:
            other = by_id[doc.meta.doc_id].path.name
            raise _fail(doc.path, f"doc_id {doc.meta.doc_id} is already used by {other}")
        by_id[doc.meta.doc_id] = doc

    for doc in documents:
        meta = doc.meta
        if meta.superseded_by is not None:
            newer = by_id.get(meta.superseded_by)
            if newer is None:
                raise _fail(doc.path, f"superseded_by {meta.superseded_by} does not exist")
            if newer.meta.status != "current" or newer.meta.supersedes != meta.doc_id:
                raise _fail(
                    doc.path,
                    f"{meta.superseded_by} must be current and list supersedes: {meta.doc_id}",
                )
        if meta.supersedes is not None:
            older = by_id.get(meta.supersedes)
            if older is None or older.meta.superseded_by != meta.doc_id:
                raise _fail(doc.path, f"supersedes {meta.supersedes} is not reciprocated")
    return documents
