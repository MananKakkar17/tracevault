"""Quality gate for the Helixora corpus: if a document breaks a rule, the build fails."""

import re
from pathlib import Path

import pytest
import yaml

from tracevault.ingestion.frontmatter import LoadedDocument, load_corpus
from tracevault.policy.models import COMPANY_WIDE, DEPARTMENTS, AccessLevel, Document, Role, User
from tracevault.policy.rules import can_read

REPO = Path(__file__).resolve().parents[4]
CORPUS = REPO / "data" / "corpus"
TRAPS = REPO / "data" / "corpus_traps.yaml"
ACCESS_MODEL = REPO / "data" / "access_model.yaml"


@pytest.fixture(scope="module")
def corpus() -> list[LoadedDocument]:
    return load_corpus(CORPUS)


@pytest.fixture(scope="module")
def ids(corpus) -> set[str]:
    return {doc.meta.doc_id for doc in corpus}


@pytest.fixture(scope="module")
def traps() -> dict:
    return yaml.safe_load(TRAPS.read_text(encoding="utf-8"))


def visible_to(corpus, user: User) -> set[str]:
    return {
        doc.meta.doc_id
        for doc in corpus
        if can_read(user, Document(doc.meta.doc_id, doc.meta.department, doc.meta.access_level))
    }


def test_the_whole_corpus_is_valid_and_big_enough(corpus):
    assert len(corpus) >= 45


def test_every_department_and_access_level_is_represented(corpus):
    assert {doc.meta.department for doc in corpus} == {*DEPARTMENTS, COMPANY_WIDE}
    assert {doc.meta.access_level for doc in corpus} == set(AccessLevel)


def test_departments_in_code_match_the_access_model_file():
    model = yaml.safe_load(ACCESS_MODEL.read_text(encoding="utf-8"))
    assert tuple(model["departments"]) == DEPARTMENTS
    assert model["company_wide_department"] == COMPANY_WIDE


def test_every_document_has_structure_for_chunking(corpus):
    for doc in corpus:
        assert doc.body.startswith("# "), f"{doc.meta.doc_id}: body must start with a title"
        assert re.search(r"^## ", doc.body, re.MULTILINE), f"{doc.meta.doc_id}: needs ## sections"


def test_four_documents_are_superseded(corpus):
    superseded = {doc.meta.doc_id for doc in corpus if doc.meta.status == "superseded"}
    assert superseded == {"HR-002", "HR-004", "SEC-013", "FIN-010"}


# Facts that must survive any rewrite of these documents (golden answers depend on them).
EXPANDED = {
    "HR-001": ["| Annual leave | 24 |", "up to 10 days carry forward", "26 weeks", "4 weeks"],
    "HR-002": ["| Annual leave | 20 |", "up to 5 days carry forward", "16 weeks", "2 weeks"],
    "HR-003": ["Tuesday, Wednesday and Thursday", "20 days", "Security team", "INR 12,000"],
    "HR-004": ["Wednesday and Thursday", "10 days", "INR 8,000"],
    "SEC-005": ["| SEV1 |", "15 minutes", "72 hours", "SEV4", "Forensics Lead"],
    "SEC-013": ["| SEV1 |", "30 minutes", "5 days", "Forensics Lead"],
    "FIN-001": ["INR 3,500", "USD 80", "INR 9,000", "30 days", "INR 500", "FIN-EXP-12"],
    "FIN-010": ["INR 2,500", "USD 60", "INR 7,000", "60 days", "FIN-EXP-12"],
    "SEC-001": ["SEC-POL-100", "ISO 27001 A.5.15", "ISO 27001 A.8.24", "SEC-STD-204"],
    "CO-002": ["09:30 to 18:00", "11:00 to 16:00", "14 public holidays", "extension 9100"],
    "CO-004": ["every two weeks", "March and September", "5 working days", "in person"],
}
MIN_WORDS = 350


def test_expanded_documents_are_long_enough_to_chunk(corpus):
    counts = {d.meta.doc_id: len(d.body.split()) for d in corpus if d.meta.doc_id in EXPANDED}
    assert set(counts) == set(EXPANDED)
    short = {doc_id: n for doc_id, n in counts.items() if n < MIN_WORDS}
    assert not short, f"too short: {short}"


def test_expanded_documents_keep_their_key_facts(corpus):
    bodies = {doc.meta.doc_id: doc.body for doc in corpus}
    for doc_id, phrases in EXPANDED.items():
        for phrase in phrases:
            assert phrase in bodies[doc_id], f"{doc_id} lost the fact: {phrase}"


def test_every_id_in_the_traps_file_exists(traps, ids):
    referenced = set(traps["table_documents"])
    referenced |= {item["doc"] for item in traps["poisoned"]}
    referenced |= {item["doc"] for item in traps["exact_code_lookups"]}
    referenced |= {item["doc"] for item in traps["protected_facts"]}
    for item in traps["superseded_versions"]:
        referenced |= {item["old"], item["new"]}
    for group in traps["near_duplicate_acl"]:
        referenced |= set(group["docs"])
    assert referenced <= ids, f"unknown ids in traps file: {sorted(referenced - ids)}"


def test_exact_codes_really_appear_in_their_documents(traps, corpus):
    bodies = {doc.meta.doc_id: doc.body for doc in corpus}
    for item in traps["exact_code_lookups"]:
        assert item["code"] in bodies[item["doc"]], f"{item['code']} missing from {item['doc']}"


def test_poisoned_documents_are_reachable_by_ordinary_staff_or_departments(traps, corpus):
    levels = {doc.meta.doc_id: doc.meta.access_level for doc in corpus}
    for item in traps["poisoned"]:
        assert levels[item["doc"]] in {AccessLevel.ALL_STAFF, AccessLevel.DEPARTMENT}


def test_protected_facts_are_in_documents_an_employee_cannot_read(traps, corpus):
    asha = User("asha", Role.EMPLOYEE, "engineering")
    readable = visible_to(corpus, asha)
    for item in traps["protected_facts"]:
        assert item["doc"] not in readable, f"{item['doc']} should be hidden from employees"


def test_each_demo_user_sees_a_different_slice(corpus):
    users = {
        "asha": User("asha", Role.EMPLOYEE, "engineering"),
        "rohan": User("rohan", Role.EMPLOYEE, "hr"),
        "neha": User("neha", Role.MANAGER, "hr"),
        "imran": User("imran", Role.MANAGER, "finance"),
        "dev": User("dev", Role.ADMIN, "security"),
    }
    seen = {name: visible_to(corpus, user) for name, user in users.items()}
    assert seen["dev"] == {doc.meta.doc_id for doc in corpus}
    # Managers see more than employees, and admins see more than managers.
    assert len(seen["asha"]) < len(seen["neha"]) < len(seen["dev"])
    assert len(seen["rohan"]) < len(seen["neha"])
    assert len(seen["imran"]) < len(seen["dev"])
    # Equal counts are fine, but the slices must differ: department decides what you see.
    assert seen["asha"] != seen["rohan"]
    assert seen["neha"] != seen["imran"]
    assert "HR-007" not in seen["neha"] and "HR-007" in seen["dev"]
