"""The account table against the real Postgres from docker compose (skipped if it is down)."""

import os
import uuid

import pytest

from tracevault.api.main import postgres_conninfo
from tracevault.core.settings import get_settings
from tracevault.db.users import Account, PostgresUsers, UserStoreError
from tracevault.policy.models import Role


@pytest.fixture
def users():
    store = PostgresUsers(
        postgres_conninfo(get_settings()), table=f"users_test_{uuid.uuid4().hex[:8]}"
    )
    try:
        store.ensure_schema()
    except UserStoreError:
        reason = "Postgres is not available; run: docker compose up -d"
        if os.environ.get("TRACEVAULT_REQUIRE_SERVICES"):
            pytest.fail(reason)
        pytest.skip(reason)
    yield store
    store.drop_schema()


def account(**changes) -> Account:
    values = {
        "user_id": "asha",
        "display_name": "Asha",
        "role": Role.EMPLOYEE,
        "department": "engineering",
        "password_hash": "hash",
    }
    return Account(**{**values, **changes})


def test_accounts_are_stored_updated_and_revoked(users):
    users.upsert(account())
    assert users.get("asha") == account()

    users.revoke_tokens("asha")
    assert users.get("asha").token_version == 1

    users.upsert(account(role=Role.MANAGER))
    updated = users.get("asha")
    assert updated.role == Role.MANAGER
    assert updated.token_version == 2, "changing an account ends its sessions"


def test_people_can_be_added_listed_and_changed(users):
    assert users.create(account(user_id="priya", must_change_password=True))
    assert not users.create(account(user_id="priya")), "a name is only given out once"
    users.upsert(account())
    assert [a.user_id for a in users.list()] == ["asha", "priya"]
    assert users.get("priya").must_change_password

    changed = users.change("priya", role=Role.MANAGER, is_active=False, must_change_password=False)
    assert (changed.role, changed.is_active, changed.must_change_password) == (
        Role.MANAGER,
        False,
        False,
    )
    assert changed.token_version == 1, "any change ends the person's sessions"
    assert users.change("nobody", is_active=False) is None
    with pytest.raises(ValueError, match="cannot be changed"):
        users.change("priya", display_name="Someone Else")


@pytest.mark.parametrize("name", ["nobody", "asha' OR '1'='1", "asha; DROP TABLE users; --"])
def test_hostile_usernames_match_nothing(users, name):
    users.upsert(account())
    assert users.get(name) is None
    assert users.get("asha") is not None


def test_the_database_refuses_an_unknown_department(users):
    with pytest.raises(Exception, match="check constraint"):
        users.upsert(account(department="marketing"))


def test_the_demo_flag_is_stored_and_survives_an_upsert(users):
    users.upsert(account(user_id="demo_employee", is_demo=True))
    assert users.get("demo_employee").is_demo is True
    users.upsert(account(user_id="demo_employee", display_name="Renamed", is_demo=True))
    assert users.get("demo_employee").display_name == "Renamed"
    assert users.get("demo_employee").is_demo is True
    assert users.create(account(user_id="plain")) and users.get("plain").is_demo is False
