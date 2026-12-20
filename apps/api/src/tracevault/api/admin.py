"""Administrator endpoints: people, audit history, role lens and evaluations.

Every route here depends on `Admin`, which refuses anyone who is not an administrator.
Everything an administrator does is written to the audit log.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field, StringConstraints, field_validator

from tracevault.api.ops import Metrics
from tracevault.auth.limiter import RateLimiter
from tracevault.auth.passwords import hash_password, new_temporary_password
from tracevault.db.audit import AuditEntry, AuditLog, Event
from tracevault.db.usage import Usage
from tracevault.db.users import Account, UserStore
from tracevault.evals.report import read_results
from tracevault.evals.retrieval import run_live
from tracevault.policy.models import DEPARTMENTS, Role
from tracevault.rag.lens import Lens
from tracevault.retrieval.retriever import Retriever

log = logging.getLogger("tracevault.admin")

USER_ID = r"^[a-z][a-z0-9_]{2,31}$"
UserId = Annotated[str, PathParam(pattern=USER_ID)]


class UserOut(BaseModel):
    user_id: str
    display_name: str
    role: str
    department: str
    is_active: bool
    must_change_password: bool
    is_demo: bool = False


class AddUserBody(BaseModel):
    user_id: Annotated[str, StringConstraints(pattern=USER_ID)]
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    role: Role
    department: str

    @field_validator("department")
    @classmethod
    def known_department(cls, value: str) -> str:
        if value not in DEPARTMENTS:
            raise ValueError("unknown department")
        return value


class ChangeUserBody(BaseModel):
    role: Role | None = None
    department: str | None = None
    is_active: bool | None = None

    @field_validator("department")
    @classmethod
    def known_department(cls, value: str | None) -> str | None:
        if value is not None and value not in DEPARTMENTS:
            raise ValueError("unknown department")
        return value


class Created(BaseModel):
    user: UserOut
    temporary_password: str


class Reset(BaseModel):
    temporary_password: str


class ClearBody(BaseModel):
    older_than_days: Annotated[int, Field(ge=1, le=3650)] | None = None  # None means everything


class Cleared(BaseModel):
    removed: int


class LensBody(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    user_ids: Annotated[
        list[Annotated[str, StringConstraints(pattern=USER_ID)]], Field(min_length=2, max_length=4)
    ]
    answers: bool = False


class LensDocOut(BaseModel):
    doc_id: str
    title: str
    access_level: str


class LensCitation(BaseModel):
    number: int
    doc_id: str
    title: str


class LensAnswerOut(BaseModel):
    text: str
    abstained: bool
    blocked: bool
    citations: list[LensCitation]


class LensPerson(BaseModel):
    user: UserOut
    documents: list[LensDocOut]
    answer: LensAnswerOut | None
    problem: str | None


def user_out(account: Account) -> UserOut:
    return UserOut(
        user_id=account.user_id,
        display_name=account.display_name,
        role=account.role.value,
        department=account.department,
        is_active=account.is_active,
        must_change_password=account.must_change_password,
        is_demo=account.is_demo,
    )


def register(
    app: FastAPI,
    Admin,  # the dependency that lets only administrators through
    Writer,  # the same, but not the read-only demo administrator
    *,
    users: UserStore,
    audit: AuditLog,
    usage: Usage,
    lens: Lens | None,
    retriever: Retriever | None,
    limiter: RateLimiter,
    daily_limit: int,
    metrics: Metrics,
) -> None:
    def note(admin: Account, event: Event, detail: str, **more) -> None:
        audit.record(
            AuditEntry(
                admin.user_id, event, admin.role.value, admin.department, detail=detail, **more
            )
        )

    # ---------------------------------------------------------------- health
    @app.get("/api/admin/system")
    def system(admin: Admin) -> dict:
        return metrics.summary()

    # ---------------------------------------------------------------- people
    @app.get("/api/admin/users")
    def list_users(admin: Admin) -> list[UserOut]:
        return [user_out(account) for account in users.list()]

    @app.post("/api/admin/users", status_code=201)
    def add_user(body: AddUserBody, admin: Writer) -> Created:
        temporary = new_temporary_password()
        account = Account(
            body.user_id,
            body.display_name,
            body.role,
            body.department,
            hash_password(temporary),
            must_change_password=True,
        )
        if not users.create(account):
            raise HTTPException(409, "That username is taken.")
        note(admin, "user_added", f"{body.user_id} ({body.role.value}, {body.department})")
        return Created(user=user_out(account), temporary_password=temporary)

    @app.patch("/api/admin/users/{user_id}")
    def change_user(user_id: UserId, body: ChangeUserBody, admin: Writer) -> UserOut:
        fields = body.model_dump(exclude_none=True)
        if not fields:
            raise HTTPException(400, "Nothing to change.")
        if user_id == admin.user_id:
            # A change ends the person's sessions, and it must not lock out the one asking.
            raise HTTPException(400, "Ask another administrator to change your own account.")
        before = users.get(user_id)
        if before is not None and before.is_demo:
            raise HTTPException(400, "Demo accounts are set by the server's settings.")
        changed = users.change(user_id, **fields) if before else None
        if before is None or changed is None:
            raise HTTPException(404, "No such person.")
        parts = []
        for name in fields:
            if name == "is_active":
                parts.append("reactivated" if changed.is_active else "deactivated")
            else:
                old, new = getattr(before, name), getattr(changed, name)
                old = getattr(old, "value", old)
                new = getattr(new, "value", new)
                parts.append(f"{name} {old} to {new}")
        note(admin, "user_changed", f"{user_id}: {', '.join(parts)}")
        return user_out(changed)

    @app.post("/api/admin/users/{user_id}/reset-password")
    def reset_password(user_id: UserId, admin: Writer) -> Reset:
        if user_id == admin.user_id:
            raise HTTPException(400, "Use Change password for your own account.")
        target = users.get(user_id)
        if target is not None and target.is_demo:
            raise HTTPException(400, "Demo accounts are set by the server's settings.")
        temporary = new_temporary_password()
        changed = users.change(
            user_id, password_hash=hash_password(temporary), must_change_password=True
        )
        if changed is None:
            raise HTTPException(404, "No such person.")
        note(admin, "password_reset", user_id)
        return Reset(temporary_password=temporary)

    # ---------------------------------------------------------------- audit history
    @app.post("/api/audit/clear")
    def clear_audit(body: ClearBody, admin: Writer) -> Cleared:
        cutoff = None
        if body.older_than_days:
            cutoff = datetime.now(UTC) - timedelta(days=body.older_than_days)
        removed = audit.clear(cutoff)
        scope = f"older than {body.older_than_days} days" if cutoff else "everything"
        # What is left behind is the fact of the deletion, so it cannot be done silently.
        note(admin, "audit_cleared", f"removed {removed} entries ({scope})")
        return Cleared(removed=removed)

    # ---------------------------------------------------------------- role lens
    @app.post("/api/admin/lens")
    def compare(body: LensBody, admin: Admin) -> list[LensPerson]:
        if body.answers and admin.is_demo:
            raise HTTPException(
                403, "The demo administrator can compare documents, but not ask the AI."
            )
        if lens is None:
            raise HTTPException(404, "Not available.")
        wait = limiter.hit(f"lens|{admin.user_id}")
        if wait is not None:
            raise HTTPException(
                429, "Too many comparisons. Wait a moment.", {"Retry-After": str(wait)}
            )
        accounts = []
        for user_id in dict.fromkeys(body.user_ids):
            account = users.get(user_id)
            if account is None or not account.is_active:
                raise HTTPException(404, "No such person.")
            accounts.append(account)
        if len(accounts) < 2:
            raise HTTPException(400, "Choose at least two different people.")
        if body.answers and usage.used_today(admin.user_id) + len(accounts) > daily_limit:
            raise HTTPException(429, "That would pass today's limit of AI answers.")

        views = lens.compare(body.question, accounts, answers=body.answers)
        calls = 0
        people = []
        for view in views:
            answer = view.answer
            if body.answers:
                usage.add(admin.user_id)
            calls += answer.model_calls if answer else 0
            people.append(
                LensPerson(
                    user=user_out(view.account),
                    documents=[LensDocOut(**vars(d)) for d in view.documents],
                    answer=answer
                    and LensAnswerOut(
                        text=answer.text,
                        abstained=answer.abstained,
                        blocked=answer.blocked,
                        citations=[LensCitation(**vars(c)) for c in answer.citations],
                    ),
                    problem=view.problem,
                )
            )
        names = ", ".join(a.user_id for a in accounts)
        audit.record(
            AuditEntry(
                admin.user_id,
                "lens",
                admin.role.value,
                admin.department,
                question=body.question,
                detail=f"compared {names}" + (" with answers" if body.answers else ""),
                model_calls=calls,
            )
        )
        return people

    # ---------------------------------------------------------------- evaluations
    @app.get("/api/admin/evals")
    def saved_results(admin: Admin) -> dict:
        return read_results()

    @app.post("/api/admin/evals/run")
    def run_search_check(admin: Admin) -> dict:
        if retriever is None:
            raise HTTPException(404, "Not available.")
        wait = limiter.hit(f"evals|{admin.user_id}")
        if wait is not None:
            raise HTTPException(
                429, "Wait a moment before running it again.", {"Retry-After": str(wait)}
            )
        result = run_live(retriever)
        verdict = "passed" if not result["problems"] else "FAILED"
        note(admin, "evals_run", f"search check {verdict}")
        return result
