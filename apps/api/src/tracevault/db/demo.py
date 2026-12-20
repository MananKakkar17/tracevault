"""Demo accounts for visitors such as recruiters.

They share one published password, so they are deliberately limited: they cannot change their
password, cannot be changed or reset by anyone, and the demo administrator can look at
everything but change nothing. Each also has a small daily allowance of questions so visitors
cannot use up the free AI quota.
"""

from dataclasses import dataclass

from tracevault.auth.passwords import hash_password, password_problem, verify_password
from tracevault.db.users import Account, UserStore
from tracevault.policy.models import Role


@dataclass(frozen=True)
class DemoPerson:
    user_id: str
    display_name: str
    role: Role
    department: str
    job: str  # shown on the sign-in page
    sees: str


DEMO_PEOPLE = (
    DemoPerson(
        "demo_employee",
        "Demo Employee",
        Role.EMPLOYEE,
        "engineering",
        "Engineer",
        "Company-wide and engineering documents",
    ),
    DemoPerson(
        "demo_manager",
        "Demo Manager",
        Role.MANAGER,
        "hr",
        "HR manager",
        "Also HR and manager-only documents",
    ),
    DemoPerson(
        "demo_admin",
        "Demo Admin",
        Role.ADMIN,
        "security",
        "Administrator (read-only)",
        "Everything, plus the admin screens, which can be looked at but not changed",
    ),
)


def ensure_demo_accounts(users: UserStore, password: str | None) -> int:
    """Create or repair the demo accounts. Returns how many were written."""
    if not password:
        return 0
    problem = password_problem(password, DEMO_PEOPLE[0].user_id)
    if problem:
        raise SystemExit(f"DEMO_PASSWORD is not allowed: {problem}")
    written = 0
    for person in DEMO_PEOPLE:
        existing = users.get(person.user_id)
        same = (
            existing is not None
            and existing.is_demo
            and existing.is_active
            and existing.role is person.role
            and existing.department == person.department
            and not existing.must_change_password
            and verify_password(password, existing.password_hash)
        )
        if same:
            continue  # nothing to do, and restarting must not log everyone out
        users.upsert(
            Account(
                person.user_id,
                person.display_name,
                person.role,
                person.department,
                hash_password(password),
                is_demo=True,
            )
        )
        written += 1
    return written
