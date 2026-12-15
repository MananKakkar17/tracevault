"""Truth-table tests for the access policy (step 1.2).

If you ever change the rules, change this table first. Later, the Qdrant
search filter must agree with this table too.
"""

import pytest

from tracevault.policy.models import COMPANY_WIDE, Document, Role, User
from tracevault.policy.models import AccessLevel as L
from tracevault.policy.rules import can_read

ASHA = User("asha", Role.EMPLOYEE, "engineering")
ROHAN = User("rohan", Role.EMPLOYEE, "hr")
NEHA = User("neha", Role.MANAGER, "hr")
IMRAN = User("imran", Role.MANAGER, "finance")
DEV = User("dev", Role.ADMIN, "security")
ALL_USERS = [ASHA, ROHAN, NEHA, IMRAN, DEV]
DEPARTMENTS = ["engineering", "hr", "finance", "security", COMPANY_WIDE]


def make_doc(department: str, level: object) -> Document:
    return Document("doc-1", department, level)  # type: ignore[arg-type]


# (document department, access level, the users who may read it)
CASES = [
    ("hr", L.ALL_STAFF, {ASHA, ROHAN, NEHA, IMRAN, DEV}),
    ("finance", L.ALL_STAFF, {ASHA, ROHAN, NEHA, IMRAN, DEV}),
    (COMPANY_WIDE, L.ALL_STAFF, {ASHA, ROHAN, NEHA, IMRAN, DEV}),
    ("hr", L.DEPARTMENT, {ROHAN, NEHA, DEV}),
    ("finance", L.DEPARTMENT, {IMRAN, DEV}),
    ("security", L.DEPARTMENT, {DEV}),
    ("engineering", L.DEPARTMENT, {ASHA, DEV}),
    (COMPANY_WIDE, L.DEPARTMENT, {ASHA, ROHAN, NEHA, IMRAN, DEV}),
    ("hr", L.MANAGERS, {NEHA, DEV}),
    ("finance", L.MANAGERS, {IMRAN, DEV}),
    ("engineering", L.MANAGERS, {DEV}),
    (COMPANY_WIDE, L.MANAGERS, {NEHA, IMRAN, DEV}),
    ("hr", L.ADMIN_ONLY, {DEV}),
    ("finance", L.ADMIN_ONLY, {DEV}),
    (COMPANY_WIDE, L.ADMIN_ONLY, {DEV}),
]


@pytest.mark.parametrize(
    ("department", "level", "readers"),
    CASES,
    ids=[f"{dept}-{level}" for dept, level, _ in CASES],
)
def test_truth_table(department, level, readers):
    for user in ALL_USERS:
        expected = user in readers
        actual = can_read(user, make_doc(department, level))
        assert actual == expected, f"{user.user_id} on {department}/{level}: got {actual}"


@pytest.mark.parametrize("bad_level", ["top_secret", "", None, "ADMIN_ONLY"])
def test_unknown_access_level_is_denied_to_everyone_even_admins(bad_level):
    for user in ALL_USERS:
        assert can_read(user, make_doc("hr", bad_level)) is False, user.user_id


def test_only_admins_read_admin_only_documents():
    for department in DEPARTMENTS:
        for user in ALL_USERS:
            allowed = can_read(user, make_doc(department, L.ADMIN_ONLY))
            assert allowed == (user.role == Role.ADMIN)


def test_employees_never_read_manager_level_documents():
    for department in DEPARTMENTS:
        for user in ALL_USERS:
            if user.role == Role.EMPLOYEE:
                assert can_read(user, make_doc(department, L.MANAGERS)) is False


def test_a_manager_never_crosses_into_another_department():
    assert can_read(NEHA, make_doc("finance", L.MANAGERS)) is False
    assert can_read(IMRAN, make_doc("hr", L.MANAGERS)) is False
    assert can_read(IMRAN, make_doc("hr", L.DEPARTMENT)) is False


def test_admins_read_every_document_with_a_valid_level():
    for department in DEPARTMENTS:
        for level in L:
            assert can_read(DEV, make_doc(department, level)) is True
