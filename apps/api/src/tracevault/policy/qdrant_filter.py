"""The access rule, written as a Qdrant filter.

This must give exactly the same answers as policy.rules.can_read. A test checks
that for every demo user and every document. The filter is applied INSIDE the
search (pre-filtering), so documents a user may not read are never candidates.
"""

from qdrant_client import models

from tracevault.policy.models import COMPANY_WIDE, ROLE_RANK, AccessLevel, Role, User


def _is(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _any(key: str, values: list[str]) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchAny(any=values))


def acl_filter(user: User) -> models.Filter:
    # Fail closed: an access level that is not one of the four valid values never matches.
    valid_levels = [level.value for level in AccessLevel]
    if user.role == Role.ADMIN:
        return models.Filter(must=[_any("access_level", valid_levels)])

    own_scope = [user.department, COMPANY_WIDE]
    branches: list[models.Condition] = [
        _is("access_level", AccessLevel.ALL_STAFF.value),
        models.Filter(
            must=[_is("access_level", AccessLevel.DEPARTMENT.value), _any("department", own_scope)]
        ),
    ]
    if ROLE_RANK[user.role] >= ROLE_RANK[Role.MANAGER]:
        branches.append(
            models.Filter(
                must=[
                    _is("access_level", AccessLevel.MANAGERS.value),
                    _any("department", own_scope),
                ]
            )
        )
    return models.Filter(should=branches)
