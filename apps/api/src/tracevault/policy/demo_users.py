"""The fictional people used in demos, tests and (next step) the login database."""

from tracevault.policy.models import Role, User

DEMO_USERS: dict[str, User] = {
    "asha": User("asha", Role.EMPLOYEE, "engineering"),
    "rohan": User("rohan", Role.EMPLOYEE, "hr"),
    "neha": User("neha", Role.MANAGER, "hr"),
    "imran": User("imran", Role.MANAGER, "finance"),
    "dev": User("dev", Role.ADMIN, "security"),
}
