"""The vocabulary of the access model (mirrors data/access_model.yaml)."""

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    ADMIN = "admin"


# Higher rank = more trust. Lets you write "at least a manager" as a comparison.
ROLE_RANK: dict[Role, int] = {Role.EMPLOYEE: 1, Role.MANAGER: 2, Role.ADMIN: 3}


class AccessLevel(StrEnum):
    ALL_STAFF = "all_staff"
    DEPARTMENT = "department"
    MANAGERS = "managers"
    ADMIN_ONLY = "admin_only"


DEPARTMENTS: tuple[str, ...] = ("engineering", "hr", "finance", "security")

# A document owned by no single department (handbook, code of conduct).
COMPANY_WIDE = "company"


@dataclass(frozen=True)
class User:
    user_id: str
    role: Role
    department: str


@dataclass(frozen=True)
class Document:
    doc_id: str
    department: str  # owning department, or COMPANY_WIDE
    access_level: AccessLevel
