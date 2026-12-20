"""Administrator features: people, passwords, audit history, role lens and evaluations."""

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from tracevault.api.app import COOKIE, create_app
from tracevault.auth.passwords import hash_password, password_problem, verify_password
from tracevault.db.audit import AuditEntry, MemoryAudit
from tracevault.db.usage import MemoryUsage
from tracevault.db.users import Account, MemoryUsers
from tracevault.evals.report import read_results
from tracevault.llm.client import FakeLLM
from tracevault.policy.models import Role
from tracevault.rag.answer import Assistant
from tracevault.rag.lens import Lens
from tracevault.rag.service import AskService
from tracevault.retrieval.retriever import Source

PASSWORD = "a-test-password"
HASH = hash_password(PASSWORD)
SECRET = "unit-test-signing-secret-that-is-long-enough"
STRONG = "correct horse battery staple"


class ByRole:
    """A searcher that gives managers and admins more documents, like the real filter."""

    DOCS = [
        ("HR-005", "all_staff", "Compensation Overview"),
        ("HR-006", "managers", "Manager Compensation Guide"),
        ("HR-007", "admin_only", "Salary Bands 2026"),
    ]
    LEVEL = {"employee": 1, "manager": 2, "admin": 3}

    def search(self, question, user):
        reach = self.LEVEL[user.role.value]
        return [
            Source(doc_id, title, 1, "2026-01-01", f"text of {doc_id}", 0.9, level)
            for number, (doc_id, level, title) in enumerate(self.DOCS, start=1)
            if number <= reach
        ]


@pytest.fixture
def users() -> MemoryUsers:
    return MemoryUsers(
        Account("asha", "Asha", Role.EMPLOYEE, "engineering", HASH),
        Account("neha", "Neha", Role.MANAGER, "hr", HASH),
        Account("dev", "Dev", Role.ADMIN, "security", HASH),
        Account("boss", "Boss", Role.ADMIN, "security", HASH),
    )


@pytest.fixture
def audit() -> MemoryAudit:
    return MemoryAudit()


@pytest.fixture
def usage() -> MemoryUsage:
    return MemoryUsage()


def make_client(users, audit, usage, *, daily_limit=40, answer="Done [1].") -> TestClient:
    assistant = Assistant(ByRole(), FakeLLM(answer))
    app = create_app(
        users=users,
        asking=AskService(assistant, audit, usage=usage, daily_limit=daily_limit),
        audit=audit,
        usage=usage,
        lens=Lens(ByRole(), assistant),
        daily_limit=daily_limit,
        jwt_secret=SECRET,
    )
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(users, audit, usage) -> TestClient:
    return make_client(users, audit, usage)


def sign_in(client, username="dev", password=PASSWORD):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response


ADD = {"user_id": "priya", "display_name": "Priya", "role": "employee", "department": "finance"}


# ---------------------------------------------------------------- who may use it


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/api/admin/users", None),
        ("post", "/api/admin/users", ADD),
        ("patch", "/api/admin/users/asha", {"is_active": False}),
        ("post", "/api/admin/users/asha/reset-password", None),
        ("post", "/api/audit/clear", {}),
        ("post", "/api/admin/lens", {"question": "salary?", "user_ids": ["asha", "neha"]}),
        ("get", "/api/admin/evals", None),
        ("post", "/api/admin/evals/run", None),
        ("get", "/api/audit", None),
    ],
)
def test_nobody_but_an_administrator_gets_in(client, users, method, path, body):
    assert (
        getattr(client, method)(path, **({"json": body} if body is not None else {})).status_code
        == 401
    )
    for name in ("asha", "neha"):
        sign_in(client, name)
        response = getattr(client, method)(path, **({"json": body} if body is not None else {}))
        assert response.status_code == 403, (name, path)
        assert users.get("asha").is_active and "priya" not in users.accounts


# ---------------------------------------------------------------- people


def test_adding_someone_gives_a_one_time_password_that_must_be_replaced(client, users, audit):
    sign_in(client)
    response = client.post("/api/admin/users", json=ADD)
    assert response.status_code == 201
    temporary = response.json()["temporary_password"]
    assert len(temporary) >= 16 and response.json()["user"]["must_change_password"]
    assert verify_password(temporary, users.get("priya").password_hash)
    assert temporary not in repr(audit.entries), "the password is never written to the log"
    assert audit.entries[-1].detail == "priya (employee, finance)"
    assert client.get("/api/admin/users").json()[-1]["user_id"] == "priya"
    assert "password_hash" not in client.get("/api/admin/users").text

    assert client.post("/api/admin/users", json=ADD).status_code == 409


@pytest.mark.parametrize(
    "bad",
    [
        {"user_id": "Priya"},
        {"user_id": "p"},
        {"user_id": "priya; drop"},
        {"role": "owner"},
        {"department": "marketing"},
        {"display_name": "  "},
    ],
)
def test_bad_details_are_refused(client, users, bad):
    sign_in(client)
    assert client.post("/api/admin/users", json={**ADD, **bad}).status_code == 422
    assert "priya" not in users.accounts


def test_a_new_person_can_do_nothing_until_they_choose_a_password(client):
    sign_in(client)
    temporary = client.post("/api/admin/users", json=ADD).json()["temporary_password"]
    client.post("/api/auth/logout")

    sign_in(client, "priya", temporary)
    assert client.get("/api/auth/me").json()["must_change_password"] is True
    for call in (
        lambda: client.post("/api/ask", json={"question": "hello there"}),
        lambda: client.get("/api/admin/users"),
    ):
        blocked = call()
        assert blocked.status_code == 403 and blocked.json() == {
            "detail": "Choose a new password first."
        }

    change = client.post(
        "/api/auth/password", json={"current_password": temporary, "new_password": STRONG}
    )
    assert change.status_code == 200 and change.json()["must_change_password"] is False
    assert client.post("/api/ask", json={"question": "hello there"}).status_code == 200


@pytest.mark.parametrize(
    ("new", "message"),
    [
        ("short", "at least 12"),
        ("asha-and-more-letters", "username"),
        ("password123456", "too easy"),
        ("aaaaaaaaaaaaaaaa", "too easy"),
        (PASSWORD + "!!!!", None),  # fine: long enough, not common
    ],
)
def test_the_password_rules(client, new, message):
    sign_in(client, "asha")
    response = client.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": new}
    )
    if message:
        assert response.status_code == 400 and message in response.json()["detail"]
    else:
        assert response.status_code == 200


def test_changing_a_password_needs_the_current_one_and_ends_other_sessions(client, users):
    sign_in(client, "asha")
    old = client.cookies[COOKIE]
    wrong = client.post(
        "/api/auth/password", json={"current_password": "nope", "new_password": STRONG}
    )
    assert wrong.status_code == 400
    same = client.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": PASSWORD}
    )
    assert same.status_code == 400

    assert (
        client.post(
            "/api/auth/password", json={"current_password": PASSWORD, "new_password": STRONG}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/me").status_code == 200, "this browser stays signed in"
    client.cookies.set(COOKIE, old)
    assert client.get("/api/auth/me").status_code == 401, "an older session does not"


def test_guessing_the_current_password_is_limited(client):
    sign_in(client, "asha")
    codes = [
        client.post(
            "/api/auth/password", json={"current_password": f"guess{n}", "new_password": STRONG}
        ).status_code
        for n in range(6)
    ]
    assert codes == [400] * 5 + [429]


def test_deactivating_and_changing_someone_applies_immediately(client, users, audit):
    sign_in(client)
    other = TestClient(client.app, base_url="https://testserver")
    sign_in(other, "asha")
    assert other.get("/api/auth/me").status_code == 200

    response = client.patch("/api/admin/users/asha", json={"is_active": False, "role": "manager"})
    assert response.status_code == 200 and response.json()["is_active"] is False
    assert other.get("/api/auth/me").status_code == 401
    assert audit.entries[-1].event == "user_changed"
    assert audit.entries[-1].detail == "asha: role employee to manager, deactivated"
    assert (
        client.patch("/api/admin/users/nobody_here", json={"is_active": False}).status_code == 404
    )
    assert client.patch("/api/admin/users/asha", json={}).status_code == 400


def test_an_administrator_cannot_lock_themselves_out(client):
    sign_in(client)
    for body in ({"is_active": False}, {"role": "employee"}, {"department": "hr"}):
        assert client.patch("/api/admin/users/dev", json=body).status_code == 400
    assert client.post("/api/admin/users/dev/reset-password").status_code == 400
    assert client.patch("/api/admin/users/boss", json={"department": "hr"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_resetting_a_password_replaces_it_and_forces_a_change(client, users):
    sign_in(client)
    other = TestClient(client.app, base_url="https://testserver")
    sign_in(other, "asha")
    temporary = client.post("/api/admin/users/asha/reset-password").json()["temporary_password"]
    assert other.get("/api/auth/me").status_code == 401
    assert users.get("asha").must_change_password
    assert not verify_password(PASSWORD, users.get("asha").password_hash)
    assert sign_in(other, "asha", temporary).json()["must_change_password"] is True


def test_the_password_checker():
    assert password_problem(STRONG, "asha") is None
    assert password_problem("Asha-Is-Great-2026", "asha") == "Do not include your username."


# ---------------------------------------------------------------- audit history


def test_clearing_history_removes_it_but_leaves_a_note_of_who_did_it(client, audit):
    sign_in(client)
    audit.record(AuditEntry("asha", "ask", question="old"))
    audit.record(AuditEntry("asha", "ask", question="another"))
    response = client.post("/api/audit/clear", json={})
    assert response.json()["removed"] == 3  # two questions and the sign-in
    left = client.get("/api/audit").json()
    assert [e["event"] for e in left] == ["audit_cleared"]
    assert left[0]["user_id"] == "dev" and "removed 3 entries (everything)" in left[0]["detail"]


@pytest.mark.parametrize("days", [0, -1, 5000, "all"])
def test_a_clearing_period_must_be_sensible(client, days):
    sign_in(client)
    assert client.post("/api/audit/clear", json={"older_than_days": days}).status_code == 422


def test_clearing_only_old_history_keeps_recent_history(client, audit):
    from datetime import UTC, datetime, timedelta

    sign_in(client)
    audit.record(
        AuditEntry("asha", "ask", question="ancient", at=datetime.now(UTC) - timedelta(days=100))
    )
    assert client.post("/api/audit/clear", json={"older_than_days": 30}).json()["removed"] == 1
    assert [e["event"] for e in client.get("/api/audit").json()] == ["audit_cleared", "login"]


def test_clearing_history_does_not_reset_the_daily_allowance(users, audit, usage):
    client = make_client(users, audit, usage, daily_limit=1)
    sign_in(client, "asha")
    assert client.post("/api/ask", json={"question": "first one?"}).status_code == 200
    assert client.post("/api/ask", json={"question": "second one?"}).status_code == 429
    admin = TestClient(client.app, base_url="https://testserver")
    sign_in(admin)
    admin.post("/api/audit/clear", json={})
    assert client.post("/api/ask", json={"question": "third one?"}).status_code == 429


# ---------------------------------------------------------------- role lens


def lens(client, **body):
    return client.post("/api/admin/lens", json={"question": "What is the salary band?", **body})


def test_the_lens_shows_each_person_only_what_they_would_be_given(client, audit, usage):
    sign_in(client)
    response = lens(client, user_ids=["asha", "neha", "dev"])
    assert response.status_code == 200
    seen = {p["user"]["user_id"]: [d["doc_id"] for d in p["documents"]] for p in response.json()}
    assert seen == {
        "asha": ["HR-005"],
        "neha": ["HR-005", "HR-006"],
        "dev": ["HR-005", "HR-006", "HR-007"],
    }
    assert all(p["answer"] is None for p in response.json())
    assert usage.used_today("dev") == 0, "looking costs no model requests"
    assert (
        audit.entries[-1].event == "lens" and audit.entries[-1].detail == "compared asha, neha, dev"
    )


def test_the_lens_can_also_ask_the_model_as_each_person(users, audit, usage):
    client = make_client(users, audit, usage, answer="Banded [1].")
    sign_in(client)
    people = lens(client, user_ids=["asha", "dev"], answers=True).json()
    assert [p["answer"]["text"] for p in people] == ["Banded [1].", "Banded [1]."]
    assert people[0]["answer"]["citations"][0]["doc_id"] == "HR-005"
    assert usage.used_today("dev") == 2


def test_the_lens_respects_the_daily_limit(users, audit, usage):
    client = make_client(users, audit, usage, daily_limit=1)
    sign_in(client)
    assert lens(client, user_ids=["asha", "dev"], answers=True).status_code == 429
    assert lens(client, user_ids=["asha", "dev"]).status_code == 200


@pytest.mark.parametrize(
    ("ids", "status"),
    [(["asha"], 422), (["asha", "asha"], 400), (["asha", "ghost"], 404), (["a", "b"], 422)],
)
def test_the_lens_checks_who_is_being_compared(client, ids, status):
    sign_in(client)
    assert lens(client, user_ids=ids).status_code == status


def test_the_lens_will_not_show_someone_who_was_deactivated(client, users):
    users.accounts["asha"] = replace(users.accounts["asha"], is_active=False)
    sign_in(client)
    assert lens(client, user_ids=["asha", "neha"]).status_code == 404


# ---------------------------------------------------------------- evaluations


def test_saved_results_are_read_and_a_missing_file_is_just_empty(tmp_path):
    assert read_results(tmp_path) == {
        "search": None,
        "answers": None,
        "rewording": None,
        "attacks": None,
        "research": None,
        "guard": None,
    }

    def totals(recall, mrr):
        return {"totals": {"questions": 4, "recall_at_5": recall, "mrr": mrr, "leaks": 0}}

    (tmp_path / "retrieval-baseline.json").write_text(json.dumps({"meaning": totals(0.9, 0.8)}))
    cases = [{"kind": "table", "recall_at_5": 1.0, "reciprocal_rank": 0.5}]
    (tmp_path / "retrieval-new.json").write_text(
        json.dumps(
            {"combined": {**totals(0.95, 0.85), "cases": cases}, "meaning": totals(0.9, 0.8)}
        )
    )
    (tmp_path / "answers-x.json").write_text(
        json.dumps(
            {
                "model": "m",
                "passed": 1,
                "run": 2,
                "cases": [{"id": "A1", "problems": []}, {"id": "A2", "problems": ["x"]}],
            }
        )
    )
    (tmp_path / "broken.json").write_text("{not json")
    (tmp_path / "research.json").write_text(
        json.dumps({"cases": 8, "quick_passed": 7, "research_passed": 7, "results": []})
    )
    results = read_results(tmp_path)
    assert results["research"] == {"cases": 8, "quick_passed": 7, "research_passed": 7}
    assert results["search"]["before"]["recall_at_5"] == 0.9
    assert results["search"]["now"]["recall_at_5"] == 0.95
    assert results["search"]["kinds"] == [
        {"kind": "table", "questions": 1, "recall_at_5": 1.0, "mrr": 0.5}
    ]
    assert results["answers"] == {"model": "m", "passed": 1, "run": 2, "failed": ["A2"]}


def test_the_real_saved_results_are_readable():
    results = read_results()
    assert results["search"]["now"]["leaks"] == 0
    assert results["attacks"]["leaks"] == 0
    assert results["guard"]["classifier_false_alarms"] == 2


def test_the_saved_results_endpoint_returns_them(client):
    sign_in(client)
    assert client.get("/api/admin/evals").json()["search"]["now"]["recall_at_5"] > 0.9
