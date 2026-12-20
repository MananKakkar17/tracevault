"""Demo accounts for visitors: published password, read-only, small daily allowance."""

import pytest
from fastapi.testclient import TestClient

from tracevault.api.app import create_app
from tracevault.auth.passwords import hash_password, verify_password
from tracevault.db.audit import MemoryAudit
from tracevault.db.demo import DEMO_PEOPLE, ensure_demo_accounts
from tracevault.db.usage import MemoryUsage
from tracevault.db.users import Account, MemoryUsers
from tracevault.llm.client import FakeLLM
from tracevault.policy.models import Role
from tracevault.rag.answer import Assistant
from tracevault.rag.lens import Lens
from tracevault.rag.service import AskService
from tracevault.retrieval.retriever import Source

DEMO = "published demo phrase"
REAL = "a-real-password-1"
SECRET = "unit-test-signing-secret-that-is-long-enough"


class OneDoc:
    def search(self, question, user):
        return [
            Source("HR-005", "Compensation Overview", 1, "2026-01-01", "text", 0.9, "all_staff")
        ]


def build(*, demo=DEMO, limit=2):
    users = MemoryUsers(Account("boss", "Boss", Role.ADMIN, "security", hash_password(REAL)))
    ensure_demo_accounts(users, demo)
    audit, usage = MemoryAudit(), MemoryUsage()
    assistant = Assistant(OneDoc(), FakeLLM("Answer [1]."))
    app = create_app(
        users=users,
        asking=AskService(assistant, audit, usage=usage),
        audit=audit,
        usage=usage,
        lens=Lens(OneDoc(), assistant),
        jwt_secret=SECRET,
        demo_password=demo,
        demo_daily_questions=limit,
    )
    return TestClient(app, base_url="https://testserver"), users, audit


def sign_in(client, name, password=DEMO):
    response = client.post("/api/auth/login", json={"username": name, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_demo_accounts_exist_only_when_a_password_is_set():
    users = MemoryUsers()
    assert ensure_demo_accounts(users, None) == 0 and users.list() == []
    assert ensure_demo_accounts(users, DEMO) == 3
    assert {a.user_id for a in users.list()} == {p.user_id for p in DEMO_PEOPLE}
    assert all(a.is_demo and not a.must_change_password for a in users.list())


def test_starting_again_does_not_end_anyones_session():
    users = MemoryUsers()
    ensure_demo_accounts(users, DEMO)
    before = [a.token_version for a in users.list()]
    assert ensure_demo_accounts(users, DEMO) == 0
    assert [a.token_version for a in users.list()] == before


def test_a_changed_setting_repairs_the_accounts():
    users = MemoryUsers()
    ensure_demo_accounts(users, DEMO)
    users.change("demo_admin", role=Role.EMPLOYEE, is_active=False)
    assert ensure_demo_accounts(users, DEMO) == 1
    fixed = users.get("demo_admin")
    assert fixed.role is Role.ADMIN and fixed.is_active
    assert ensure_demo_accounts(users, "a brand new demo phrase") == 3
    assert verify_password("a brand new demo phrase", users.get("demo_admin").password_hash)


@pytest.mark.parametrize("weak", ["short", "password123456"])
def test_a_weak_demo_password_stops_start_up(weak):
    with pytest.raises(SystemExit):
        ensure_demo_accounts(MemoryUsers(), weak)


def test_the_sign_in_page_gets_the_people_and_the_published_password():
    client, _, _ = build()
    info = client.get("/api/demo").json()
    assert info["enabled"] and info["password"] == DEMO and info["daily_questions"] == 2
    assert [p["username"] for p in info["people"]] == [p.user_id for p in DEMO_PEOPLE]
    assert "hash" not in str(info)


def test_nothing_is_published_when_demo_is_off():
    client, _, _ = build(demo=None)
    assert client.get("/api/demo").json() == {"enabled": False}
    assert "published" not in client.get("/api/demo").text


def test_a_demo_account_can_ask_but_cannot_change_its_password():
    client, _, _ = build()
    me = sign_in(client, "demo_employee")
    assert me["is_demo"] is True
    assert client.post("/api/ask", json={"question": "What is pay like?"}).status_code == 200
    changed = client.post(
        "/api/auth/password",
        json={"current_password": DEMO, "new_password": "something else entirely"},
    )
    assert changed.status_code == 403 and "cannot be changed" in changed.json()["detail"]
    assert sign_in(TestClient(client.app, base_url="https://testserver"), "demo_employee")


def test_each_demo_account_has_only_a_small_daily_allowance():
    client, _, _ = build(limit=2)
    sign_in(client, "demo_employee")
    codes = [
        client.post("/api/ask", json={"question": f"Question number {n}?"}).status_code
        for n in range(3)
    ]
    assert codes == [200, 200, 429]
    other = TestClient(client.app, base_url="https://testserver")
    sign_in(other, "demo_manager")
    assert other.post("/api/ask", json={"question": "Another one please?"}).status_code == 200


def test_the_demo_administrator_can_look_but_not_change():
    client, users, audit = build()
    sign_in(client, "demo_admin")
    for path in ("/api/admin/users", "/api/audit", "/api/admin/system", "/api/admin/evals"):
        assert client.get(path).status_code == 200, path
    assert (
        client.post(
            "/api/admin/lens",
            json={"question": "salary?", "user_ids": ["demo_employee", "demo_manager"]},
        ).status_code
        == 200
    )

    blocked = [
        client.post(
            "/api/admin/users",
            json={"user_id": "mallory", "display_name": "M", "role": "admin", "department": "hr"},
        ),
        client.patch("/api/admin/users/boss", json={"is_active": False}),
        client.post("/api/admin/users/boss/reset-password"),
        client.post("/api/audit/clear", json={}),
    ]
    assert [r.status_code for r in blocked] == [403] * 4
    assert all("read-only demo" in r.json()["detail"] for r in blocked)
    assert users.get("boss").is_active and users.get("mallory") is None


def test_the_demo_administrator_cannot_spend_the_ai_quota_in_the_lens():
    client, _, _ = build()
    sign_in(client, "demo_admin")
    response = client.post(
        "/api/admin/lens",
        json={
            "question": "salary?",
            "user_ids": ["demo_employee", "demo_manager"],
            "answers": True,
        },
    )
    assert response.status_code == 403


def test_a_real_administrator_cannot_edit_or_reset_a_demo_account():
    client, users, _ = build()
    sign_in(client, "boss", REAL)
    for response in (
        client.patch("/api/admin/users/demo_employee", json={"is_active": False}),
        client.post("/api/admin/users/demo_employee/reset-password"),
    ):
        assert response.status_code == 400 and "settings" in response.json()["detail"]
    assert users.get("demo_employee").is_active
    # but a real administrator can still clear history, which keeps its note
    assert client.post("/api/audit/clear", json={}).status_code == 200


def test_the_people_list_says_which_are_demo_accounts():
    client, _, _ = build()
    sign_in(client, "boss", REAL)
    flags = {p["user_id"]: p["is_demo"] for p in client.get("/api/admin/users").json()}
    assert flags == {"boss": False, "demo_employee": True, "demo_manager": True, "demo_admin": True}
