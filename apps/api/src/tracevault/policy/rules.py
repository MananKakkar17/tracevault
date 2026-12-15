"""The access rule: may this user read this document?

This is the single source of truth for document access. The Qdrant search
filter (Phase 2) must give exactly the same answers as this function.
"""

from tracevault.policy.models import (
    COMPANY_WIDE,
    ROLE_RANK,
    AccessLevel,
    Document,
    Role,
    User,
)

VALID_LEVELS = frozenset(AccessLevel)


def can_read(user: User, doc: Document) -> bool:
    """Return True only if `user` is allowed to read `doc`.

    The rules, from docs/adr/0001-access-control-model.md:

      1. A document whose access level is not one of the four valid levels is
         denied to EVERYONE, admins included (fail closed).
      2. Admins may read every other document.
      3. all_staff: anyone may read.
      4. admin_only: nobody else may read.
      5. department: the user's department must match the document's department.
      6. managers: same department match, AND the user must be at least a manager.
         A COMPANY_WIDE document counts as matching every department.

    Anything not explicitly allowed stays denied.
    """
    # Rule 1 runs first: a corrupted or untagged document must not be readable
    # by anyone, so this check has to come before the admin shortcut.
    if doc.access_level not in VALID_LEVELS:
        return False

    # Rule 2
    if user.role == Role.ADMIN:
        return True

    # Rule 3
    if doc.access_level == AccessLevel.ALL_STAFF:
        return True

    # Rule 4 (admins already returned above, so everyone left is denied)
    if doc.access_level == AccessLevel.ADMIN_ONLY:
        return False

    same_department = doc.department == COMPANY_WIDE or user.department == doc.department

    # Rule 5
    if doc.access_level == AccessLevel.DEPARTMENT:
        return same_department

    # Rule 6
    if doc.access_level == AccessLevel.MANAGERS:
        is_manager = ROLE_RANK[user.role] >= ROLE_RANK[Role.MANAGER]
        return same_department and is_manager

    # Default deny: reached only if a new level is added and no rule covers it.
    return False
