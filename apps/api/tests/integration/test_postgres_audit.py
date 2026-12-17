"""The audit log against a real Postgres (skipped if it is down)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import unavailable

from tracevault.api.main import postgres_conninfo
from tracevault.core.settings import get_settings
from tracevault.db.audit import AuditEntry, PostgresAudit


@pytest.fixture
def audit():
    try:
        log = PostgresAudit(postgres_conninfo(get_settings()), f"audit_test_{uuid.uuid4().hex[:8]}")
        log.ensure_schema()
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        unavailable(f"Postgres is not available ({type(exc).__name__}); run: docker compose up -d")
    yield log
    log.drop_schema()


def test_entries_come_back_newest_first_and_can_be_filtered(audit):
    hostile = "'; DROP TABLE users; --"
    audit.record(AuditEntry("asha", "login", "employee", "engineering"))
    audit.record(AuditEntry("asha", "ask", question=hostile, outcome="blocked", flags=("rule:x",)))
    audit.record(
        AuditEntry(
            "asha", "ask", question="ok", outcome="answered", documents=("A-1",), model_calls=1
        )
    )

    assert [e.question for e in audit.recent()] == ["ok", hostile, None]
    assert [e.question for e in audit.recent("blocked")] == [hostile]
    assert [e.question for e in audit.recent("flagged")] == [hostile]
    assert [e.event for e in audit.recent("sign_ins")] == ["login"]
    assert audit.recent()[0].documents == ("A-1",)


def test_the_daily_count_includes_only_model_questions_since_then(audit):
    now = datetime.now(UTC)
    audit.record(AuditEntry("asha", "ask", model_calls=1, at=now - timedelta(days=2)))
    audit.record(AuditEntry("asha", "ask", model_calls=0, at=now))
    audit.record(AuditEntry("asha", "ask", model_calls=2, at=now))
    audit.record(AuditEntry("rohan", "ask", model_calls=1, at=now))
    assert audit.model_questions_since("asha", now - timedelta(hours=1)) == 1
