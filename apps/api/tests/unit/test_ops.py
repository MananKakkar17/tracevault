"""Running in public: headers, request ids, logs that never leak, readiness, metrics, web files."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from tracevault.api.app import create_app
from tracevault.api.ops import CSP, JsonFormatter, Metrics
from tracevault.api.web import serve_web
from tracevault.auth.passwords import hash_password
from tracevault.db.audit import MemoryAudit
from tracevault.db.usage import MemoryUsage
from tracevault.db.users import Account, MemoryUsers
from tracevault.llm.client import FakeLLM
from tracevault.policy.models import Role
from tracevault.rag.answer import Assistant
from tracevault.rag.service import AskService

PASSWORD = "a-test-password"
SECRET = "unit-test-signing-secret-that-is-long-enough"
TOKEN = "scrape-token-for-the-tests"


class NoDocs:
    def search(self, question, user):
        return []


def build(*, checks=None, metrics_token=TOKEN) -> TestClient:
    users = MemoryUsers(
        Account("asha", "Asha", Role.EMPLOYEE, "engineering", hash_password(PASSWORD)),
        Account("dev", "Dev", Role.ADMIN, "security", hash_password(PASSWORD)),
    )
    audit, usage = MemoryAudit(), MemoryUsage()
    app = create_app(
        users=users,
        asking=AskService(Assistant(NoDocs(), FakeLLM("x")), audit, usage=usage),
        audit=audit,
        usage=usage,
        jwt_secret=SECRET,
        checks=checks,
        metrics_token=metrics_token,
    )
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client() -> TestClient:
    return build()


def sign_in(client, name="dev"):
    response = client.post("/api/auth/login", json={"username": name, "password": PASSWORD})
    assert response.status_code == 200
    return response


# ---------------------------------------------------------------- headers and ids


@pytest.mark.parametrize("path", ["/api/health", "/api/documents", "/nowhere"])
def test_every_reply_carries_the_security_headers(client, path):
    headers = client.get(path).headers
    assert headers["content-security-policy"] == CSP
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "max-age=" in headers["strict-transport-security"]
    assert headers["cache-control"] == "no-store"
    assert "camera=()" in headers["permissions-policy"]


def test_the_policy_allows_nothing_from_other_sites():
    for rule in (
        "default-src 'self'",
        "script-src 'self'",
        "frame-ancestors 'none'",
        "object-src 'none'",
    ):
        assert rule in CSP
    assert "unsafe-eval" not in CSP and "*" not in CSP
    assert "script-src 'self' 'unsafe-inline'" not in CSP


def test_every_reply_gets_a_request_id_and_a_sensible_one_is_kept(client):
    assert len(client.get("/api/health").headers["x-request-id"]) == 16
    kept = client.get("/api/health", headers={"X-Request-ID": "abc-123-def-456"})
    assert kept.headers["x-request-id"] == "abc-123-def-456"
    bad = client.get("/api/health", headers={"X-Request-ID": "x" * 200})
    assert bad.headers["x-request-id"] != "x" * 200


def test_hsts_is_only_sent_when_cookies_are_secure_https():
    users = MemoryUsers()
    audit = MemoryAudit()
    app = create_app(
        users=users,
        asking=AskService(Assistant(NoDocs(), FakeLLM("x")), audit),
        audit=audit,
        jwt_secret=SECRET,
        cookie_secure=False,
    )
    assert "strict-transport-security" not in TestClient(app).get("/api/health").headers


# ---------------------------------------------------------------- logging


def test_the_access_log_has_the_path_but_never_the_query_or_a_password(client, caplog):
    caplog.set_level(logging.INFO, logger="tracevault.access")
    sign_in(client)
    client.get("/api/audit?view=blocked&secret=hunter2")
    text = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert "/api/auth/login" in text and "/api/audit" in text
    assert PASSWORD not in text and "hunter2" not in text and "secret" not in text
    record = next(r for r in caplog.records if r.path == "/api/audit")
    assert record.status == 200 and record.method == "GET" and len(record.request_id) == 16


def test_health_checks_are_not_logged(client, caplog):
    caplog.set_level(logging.INFO, logger="tracevault.access")
    client.get("/api/health")
    client.get("/api/ready")
    assert caplog.records == []


def test_the_json_formatter_writes_one_valid_object_per_line():
    record = logging.LogRecord("tracevault.access", logging.INFO, "f", 1, "GET /x 200", (), None)
    record.request_id, record.status = "abc", 200
    data = json.loads(JsonFormatter().format(record))
    assert data["message"] == "GET /x 200" and data["status"] == 200 and data["level"] == "INFO"


# ---------------------------------------------------------------- readiness


def test_ready_says_ready_when_every_part_answers():
    ok = build(checks={"database": lambda: None, "search index": lambda: None})
    response = ok.get("/api/ready")
    assert (response.status_code, response.text) == (200, "ready")


def test_ready_names_the_part_that_is_down_but_not_why():
    def broken():
        raise ConnectionError("could not connect to db.internal.example:5432 as secret_user")

    down = build(checks={"database": broken, "search index": lambda: None})
    response = down.get("/api/ready")
    assert response.status_code == 503
    assert response.text == "not ready: database"
    assert "internal" not in response.text and "secret_user" not in response.text


# ---------------------------------------------------------------- metrics


def test_metrics_need_the_token_and_do_not_exist_without_one(client):
    assert client.get("/api/metrics").status_code == 404
    assert client.get("/api/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 404
    assert (
        build(metrics_token=None)
        .get("/api/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
        .status_code
        == 404
    )


def test_metrics_count_requests_by_route_not_by_address(client):
    sign_in(client)
    client.post("/api/ask", json={"question": "anything at all?"})
    for n in range(3):
        client.get(f"/random-path-{n}")
    text = client.get("/api/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).text
    assert 'route="/api/ask",status="200"' in text
    assert 'route="unmatched"' in text and "random-path" not in text
    assert 'tracevault_request_seconds_bucket{route="/api/ask",le="+Inf"} 1' in text
    assert "tracevault_uptime_seconds" in text


def test_the_system_summary_is_for_administrators(client):
    assert client.get("/api/admin/system").status_code == 401
    sign_in(client, "asha")
    assert client.get("/api/admin/system").status_code == 403
    admin = TestClient(client.app, base_url="https://testserver")
    sign_in(admin)
    admin.post("/api/ask", json={"question": "anything at all?"})
    summary = admin.get("/api/admin/system").json()
    assert summary["questions"] == 1 and summary["server_errors"] == 0
    assert summary["requests"] >= 3 and summary["uptime_seconds"] >= 0


def test_the_slow_question_estimate_uses_the_bucket_it_falls_in():
    m = Metrics()
    for seconds in (0.2, 0.3, 0.4, 0.4, 3.0):
        m.record("POST", "/api/ask", 200, seconds)
    assert m.summary()["question_p95_seconds"] == 5.0
    m.record("POST", "/api/ask", 500, 0.1)
    assert m.summary()["server_errors"] == 1


# ---------------------------------------------------------------- the web app


@pytest.fixture
def site(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>TraceVault</title>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "outside-secret.txt").write_text("do not serve")
    client = build()
    serve_web(client.app, tmp_path)
    return client


def test_pages_of_the_app_all_get_the_app(site):
    for path in ("/", "/signin", "/documents/HR-007", "/some/deep/page"):
        response = site.get(path)
        assert response.status_code == 200 and "<title>TraceVault</title>" in response.text
        assert response.headers["cache-control"] == "no-cache"
        assert "content-security-policy" in response.headers


def test_built_files_are_cached_for_a_year_and_others_briefly(site):
    hashed = site.get("/assets/app-abc123.js")
    assert hashed.text == "console.log(1)"
    assert "immutable" in hashed.headers["cache-control"]
    assert site.get("/favicon.svg").headers["cache-control"] == "public, max-age=300"


@pytest.mark.parametrize(
    "path", ["/../outside-secret.txt", "/%2e%2e/outside-secret.txt", "/..%2foutside-secret.txt"]
)
def test_files_outside_the_site_are_never_served(site, path):
    assert "do not serve" not in site.get(path).text


def test_api_paths_that_do_not_exist_are_errors_not_the_app(site):
    response = site.get("/api/nothing-here")
    assert response.status_code == 404 and "TraceVault" not in response.text
    assert site.get("/api/health").json() == {"status": "ok"}
    assert site.get("/api").status_code == 404


def test_a_missing_build_stops_start_up_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="not built"):
        serve_web(build().app, tmp_path)


# ---------------------------------------------------------------- who is asking, first admin


def request_with(headers: dict[str, str], host: str = "10.0.0.9"):
    from starlette.requests import Request

    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request(
        {"type": "http", "headers": raw, "client": (host, 1234), "method": "GET", "path": "/"}
    )


def test_the_visitor_address_ignores_anything_a_visitor_could_have_made_up():
    from tracevault.api.ops import client_address

    honest = request_with({"X-Forwarded-For": "203.0.113.7"})
    spoofed = request_with({"X-Forwarded-For": "6.6.6.6, 203.0.113.7"})
    assert client_address(honest, 1) == client_address(spoofed, 1) == "203.0.113.7"
    assert client_address(spoofed, 0) == "10.0.0.9", "with no proxy, the header is not trusted"
    assert client_address(request_with({}), 1) == "10.0.0.9", "no header: fall back to the socket"
    assert client_address(request_with({"X-Forwarded-For": "1.1.1.1"}), 2) == "10.0.0.9"


def test_the_login_limit_follows_the_real_visitor_behind_a_proxy():
    def attempt(client, ip):
        return client.post(
            "/api/auth/login",
            json={"username": "asha", "password": "wrong-one"},
            headers={"X-Forwarded-For": f"9.9.9.9, {ip}"},
        ).status_code

    users = MemoryUsers(
        Account("asha", "Asha", Role.EMPLOYEE, "engineering", hash_password(PASSWORD))
    )
    audit = MemoryAudit()
    app = create_app(
        users=users,
        asking=AskService(Assistant(NoDocs(), FakeLLM("x")), audit),
        audit=audit,
        jwt_secret=SECRET,
        proxy_hops=1,
    )
    client = TestClient(app, base_url="https://testserver")
    assert [attempt(client, "1.2.3.4") for _ in range(6)] == [401] * 5 + [429]
    assert attempt(client, "5.6.7.8") == 401, "someone else is not locked out by them"


def test_the_first_admin_is_created_once_and_must_choose_a_new_password():
    from tracevault.db.bootstrap import ensure_first_admin

    users = MemoryUsers()
    assert ensure_first_admin(users, "Owner", "a long temporary phrase") is True
    created = users.get("owner")
    assert created.role is Role.ADMIN and created.must_change_password
    assert ensure_first_admin(users, "owner", "a different long phrase") is False
    assert users.get("owner") == created, "restarting does not reset it"
    assert ensure_first_admin(users, None, None) is False


@pytest.mark.parametrize(
    ("name", "password"), [("owner", None), (None, "a long temporary phrase"), ("owner", "short")]
)
def test_a_half_set_or_weak_first_admin_stops_start_up(name, password):
    from tracevault.db.bootstrap import ensure_first_admin

    with pytest.raises(SystemExit):
        ensure_first_admin(MemoryUsers(), name, password)
