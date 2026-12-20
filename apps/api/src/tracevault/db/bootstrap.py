"""The first administrator of a new deployment.

The free host has no shell to run a command in, so the first account is created at start-up
from two settings. It must change its password at first sign-in, after which the settings
can be deleted. If the name already exists nothing happens, so restarting is harmless.
"""

from tracevault.auth.passwords import hash_password, password_problem
from tracevault.db.users import Account, UserStore
from tracevault.policy.models import Role


def ensure_first_admin(users: UserStore, username: str | None, password: str | None) -> bool:
    """Create the account if it does not exist yet. Returns True if one was created."""
    if not username and not password:
        return False
    if not username or not password:
        raise SystemExit("Set both BOOTSTRAP_ADMIN_USER and BOOTSTRAP_ADMIN_PASSWORD, or neither.")
    name = username.strip().lower()
    problem = password_problem(password, name)
    if problem:
        raise SystemExit(f"BOOTSTRAP_ADMIN_PASSWORD is not allowed: {problem}")
    return users.create(
        Account(
            name,
            name.capitalize(),
            Role.ADMIN,
            "security",
            hash_password(password),
            must_change_password=True,
        )
    )
