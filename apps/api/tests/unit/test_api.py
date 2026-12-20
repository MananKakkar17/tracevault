"""The API with in-memory accounts and a stub assistant: login, sessions and protections."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from tracevault.api.app import COOKIE, create_app
from tracevault.auth.passwords import hash_password
from tracevault.db.audit import MemoryAudit
from tracevault.db.users import Account, MemoryUsers, UserStoreError
from tracevault.llm.client import LLMError, QuotaError
from tracevault.policy.models import Role
from tracevault.rag.answer import Answer, Citation, Step
from tracevault.rag.service import AskService
from tracevault.retrieval.library import DocumentInfo

PASSWORD = "a-test-password"
HASH = hash_password(PASSWORD)
SECRET = "unit-test-signing-secret-that-is-long-enough"


class StubAssistant:
    def __init__(self) -> None:
        self.asked: list = []
        self.error: Exception | None = None

    def ask(self, question, user):
        if self.error:
            raise self.error
        self.asked.append((question, user))
        return Answer(
            "Fourteen [1].",
            (Citation(1, "SEC-003", "Password Standard"),),
            reason="internal",
            steps=(Step("search", documents=2),),
            sources_seen=("SEC-003", "CO-007"),
        )


@pytest.fixture
def users() -> MemoryUsers:
    return MemoryUsers(
        Account("asha", "Asha", Role.EMPLOYEE, "engineering", HASH),
        Account("gone", "Gone", Role.EMPLOYEE, "hr", HASH, is_active=False),
    )


@pytest.fixture
def assistant() -> StubAssistant:
    return StubAssistant()


@pytest.fixture
def audit() -> MemoryAudit:
    return MemoryAudit()


def build(users, assistant, audit, **options):
    asking = AskService(assistant, audit, daily_limit=options.pop("daily_limit", 40))
    return create_app(users=users, asking=asking, audit=audit, jwt_secret=SECRET, **options)


@pytest.fixture
def client(users, assistant, audit) -> TestClient:
    return TestClient(build(users, assistant, audit), base_url="https://testserver")


def sign_in(client, username="asha", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_login_sets_a_locked_down_cookie_and_returns_the_profile(client):
    response = sign_in(client)
    assert response.status_code == 200
    assert response.json() == {
        "user_id": "asha",
        "display_name": "Asha",
        "role": "employee",
        "department": "engineering",
        "must_change_password": False,
        "is_demo": False,
    }
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/api"):
        assert flag in cookie
    assert client.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("username", "password"),
    [("asha", "wrong"), ("nobody", PASSWORD), ("gone", PASSWORD)],
    ids=["wrong password", "unknown user", "deactivated"],
)
def test_every_failed_login_looks_the_same(client, username, password):
    response = sign_in(client, username, password)
    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong username or password."}
    assert "set-cookie" not in response.headers


def test_repeated_failures_are_blocked_even_with_the_right_password(client):
    for _ in range(5):
        assert sign_in(client, password="wrong").status_code == 401
    blocked = sign_in(client)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/ask", "/api/auth/logout"])
def test_protected_endpoints_need_a_session(client, path):
    method = client.get if path.endswith("/me") else client.post
    kwargs = {"json": {"question": "hello there"}} if path == "/api/ask" else {}
    assert method(path, **kwargs).status_code == 401


def test_logout_makes_the_old_token_useless(client):
    sign_in(client)
    stolen = client.cookies[COOKIE]
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set(COOKIE, stolen)
    assert client.get("/api/auth/me").status_code == 401


def test_deactivation_and_role_changes_apply_on_the_next_request(client, users, assistant):
    sign_in(client)
    users.upsert(replace(users.get("asha"), role=Role.MANAGER, department="hr"))
    client.post("/api/ask", json={"question": "What is the policy?"})
    asked_as = assistant.asked[-1][1]
    assert (asked_as.role, asked_as.department) == (Role.MANAGER, "hr")

    users.upsert(replace(users.get("asha"), is_active=False))
    assert client.get("/api/auth/me").status_code == 401


def test_ask_returns_the_answer_without_internal_details(client, assistant):
    sign_in(client)
    response = client.post("/api/ask", json={"question": "  Password length?  "})
    assert response.json() == {
        "answer": "Fourteen [1].",
        "abstained": False,
        "citations": [{"number": 1, "doc_id": "SEC-003", "title": "Password Standard"}],
        # Nothing about why, which documents were read, or what the model cost.
        "steps": [{"kind": "search", "documents": 2, "found": None, "query": None}],
        "blocked": False,
    }
    assert assistant.asked[0][0] == "Password length?"


def test_the_caller_cannot_choose_who_they_are(client, assistant):
    sign_in(client)
    client.post("/api/ask", json={"question": "salaries?", "role": "admin", "user_id": "dev"})
    assert assistant.asked[-1][1].user_id == "asha"
    assert assistant.asked[-1][1].role == Role.EMPLOYEE


def test_questions_are_rate_limited(client):
    sign_in(client)
    codes = [client.post("/api/ask", json={"question": "again?"}).status_code for _ in range(9)]
    assert codes == [200] * 8 + [429]


def test_requests_from_another_website_are_refused(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "asha", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_bad_input_is_rejected_without_repeating_it(client):
    secret_text = "my-real-password-" * 20
    response = sign_in(client, password=secret_text)
    assert response.status_code == 422
    assert "my-real-password" not in response.text


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (QuotaError("limit for model x"), 429),
        (LLMError("internal detail 123"), 502),
        (UserStoreError("database host details"), 503),
    ],
)
def test_failures_give_a_safe_message(client, assistant, error, status):
    sign_in(client)
    assistant.error = error
    response = client.post("/api/ask", json={"question": "anything?"})
    assert response.status_code == status
    assert str(error) not in response.text


def test_the_docs_page_is_off_by_default(client):
    assert client.get("/api/docs").status_code == 404


def test_a_short_signing_secret_is_refused(users, assistant):
    with pytest.raises(ValueError, match="32"):
        create_app(users=users, asking=None, audit=MemoryAudit(), jwt_secret="short")


class StubLibrary:
    def __init__(self) -> None:
        self.asked_as = []

    def list(self, user):
        self.asked_as.append(user)
        return [
            DocumentInfo("SEC-003", "Password Standard", "security", "all_staff", 1, "2026-01-01")
        ]

    def get(self, user, doc_id):
        return (self.list(user)[0], "body") if doc_id == "SEC-003" else None


@pytest.fixture
def shelf_client(users, assistant):
    library = StubLibrary()
    app = build(users, assistant, MemoryAudit(), library=library)
    return TestClient(app, base_url="https://testserver"), library


def test_documents_need_a_session_and_use_the_signed_in_account(shelf_client):
    client, library = shelf_client
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents/SEC-003").status_code == 401
    sign_in(client)
    assert [d["doc_id"] for d in client.get("/api/documents").json()] == ["SEC-003"]
    assert client.get("/api/documents/SEC-003").json()["text"] == "body"
    assert library.asked_as[-1].user_id == "asha"


@pytest.mark.parametrize(("doc_id", "status"), [("HR-007", 404), ("..%2F.env", 404), ("x", 422)])
def test_unknown_or_malformed_document_ids_give_nothing(shelf_client, doc_id, status):
    client, _ = shelf_client
    sign_in(client)
    assert client.get(f"/api/documents/{doc_id}").status_code == status


# ---------------------------------------------------------------- audit and limits


def test_every_question_and_sign_in_is_recorded(client, audit):
    sign_in(client, password="wrong")
    sign_in(client, username="hunter2-typed-in-the-wrong-box", password="x")
    sign_in(client)
    client.post("/api/ask", json={"question": "Password length?"})
    client.post("/api/auth/logout")

    events = [(e.event, e.user_id, e.outcome) for e in audit.entries]
    assert events == [
        ("login_failed", "asha", None),
        ("login_failed", "unknown name", None),
        ("login", "asha", None),
        ("ask", "asha", "answered"),
        ("logout", "asha", None),
    ]
    asked = audit.entries[3]
    assert asked.question == "Password length?" and asked.documents == ("SEC-003", "CO-007")
    assert "Fourteen" not in repr(audit.entries), "answers are not stored"


def test_only_an_administrator_can_read_the_audit_log(client, users, audit):
    sign_in(client)
    assert client.get("/api/audit").status_code == 403
    users.accounts["asha"] = replace(users.accounts["asha"], role=Role.ADMIN)
    response = client.get("/api/audit", params={"view": "sign_ins"})
    assert response.status_code == 200
    assert [row["event"] for row in response.json()] == ["login"]
    assert client.get("/api/audit", params={"view": "DROP TABLE"}).status_code == 422


def test_the_daily_limit_counts_only_questions_that_cost_a_model_call(users, audit):
    class Costly(StubAssistant):
        def ask(self, question, user):
            return replace(super().ask(question, user), model_calls=1)

    app = build(users, Costly(), audit, daily_limit=2)
    client = TestClient(app, base_url="https://testserver")
    sign_in(client)
    codes = [client.post("/api/ask", json={"question": "again?"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert audit.entries[-1].outcome == "limited"


def test_a_failed_model_call_is_recorded(client, assistant, audit):
    sign_in(client)
    assistant.error = LLMError("boom")
    assert client.post("/api/ask", json={"question": "Password length?"}).status_code == 502
    assert audit.entries[-1].outcome == "error"
