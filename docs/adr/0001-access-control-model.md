# ADR 0001: Access control model

Status: accepted (step 1.2)

## Context

TraceVault answers questions from company documents. Different people may read
different documents, and a wrong answer here is a data leak, not a bug. We need
one clear model that the ingestion pipeline, the search filter and the tests all
share.

## Decision

Combine roles (RBAC) and department (an ABAC attribute):

- Roles: `employee` < `manager` < `admin`.
- Every document has an owning department (or `company`) and one access level:
  `all_staff`, `department`, `managers`, `admin_only`.
- Admins read every document with a valid access level.
- A manager's extra access applies only inside their own department.
- A missing or unknown access level is denied to everyone and rejected at ingestion.

## Alternatives considered

| Option | Why we did not pick it |
|---|---|
| Admin limited by department | Stricter, but harder to build and demo; revisit as a hardening step |
| Managers read all departments | One compromised manager account would expose far more |
| Untagged documents default to all staff | A forgotten tag on a sensitive file would leak it company-wide |

## Consequences

- Admin accounts are high value: audit logging (Phase 2) must cover them.
- The rule is small enough to test exhaustively (see `tests/unit/test_policy.py`).
- The same rule must later be expressed as a Qdrant filter. The test table is
  the reference both implementations must agree with.
