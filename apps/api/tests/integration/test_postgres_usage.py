"""The daily counter against a real Postgres (skipped if it is down)."""

import uuid

import pytest
from conftest import unavailable

from tracevault.api.main import postgres_conninfo
from tracevault.core.settings import get_settings
from tracevault.db.usage import PostgresUsage


@pytest.fixture
def usage():
    try:
        counter = PostgresUsage(
            postgres_conninfo(get_settings()), f"usage_test_{uuid.uuid4().hex[:8]}"
        )
        counter.ensure_schema()
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        unavailable(f"Postgres is not available ({type(exc).__name__}); run: docker compose up -d")
    yield counter
    counter.drop_schema()


def test_counts_are_kept_per_person(usage):
    assert usage.used_today("asha") == 0
    for _ in range(3):
        usage.add("asha")
    usage.add("rohan")
    assert (usage.used_today("asha"), usage.used_today("rohan")) == (3, 1)
