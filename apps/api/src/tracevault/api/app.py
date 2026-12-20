"""Endpoints. `create_app` receives its dependencies, so tests can pass in fakes.

Security choices:
- The session token is in an HttpOnly, SameSite=Strict cookie: page scripts cannot read it.
- The account is loaded from the database on every request; the token only names the user.
- State-changing requests from another website are refused (Origin check).
- Error replies never echo passwords or internal details.
- Someone with a temporary password can do nothing but choose a new one.
- Administrator routes (api/admin.py) check the role on the server, not in the web app.
"""

import logging
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from tracevault.api import admin, ops
from tracevault.auth.limiter import RateLimiter
from tracevault.auth.passwords import hash_password, password_problem, verify_password
from tracevault.auth.tokens import create_token, read_token
from tracevault.db.audit import AuditEntry, AuditLog, View
from tracevault.db.demo import DEMO_PEOPLE
from tracevault.db.usage import MemoryUsage, Usage
from tracevault.db.users import Account, UserStore, UserStoreError
from tracevault.llm.client import LLMError, QuotaError
from tracevault.policy.models import Role
from tracevault.rag.lens import Lens
from tracevault.rag.service import AskService, DailyLimit
from tracevault.retrieval.library import DocumentLibrary
from tracevault.retrieval.retriever import Retriever

log = logging.getLogger("tracevault.api")

COOKIE = "tv_session"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AskBody(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    mode: Literal["quick", "research"] = "quick"


class Me(BaseModel):
    user_id: str
    display_name: str
    role: str
    department: str
    must_change_password: bool = False
    is_demo: bool = False


class PasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class CitationOut(BaseModel):
    number: int
    doc_id: str
    title: str


class StepOut(BaseModel):
    kind: str
    documents: int | None = None
    found: bool | None = None
    query: str | None = None


class AskOut(BaseModel):
    answer: str
    abstained: bool
    citations: list[CitationOut]
    steps: list[StepOut] = []
    blocked: bool = False


class AuditOut(BaseModel):
    at: datetime
    user_id: str
    event: str
    role: str | None
    department: str | None
    question: str | None
    detail: str | None
    outcome: str | None
    documents: list[str]
    flags: list[str]
    duration_ms: int


class DocumentOut(BaseModel):
    doc_id: str
    title: str
    department: str
    access_level: str
    version: int
    effective_date: str


class DocumentDetail(DocumentOut):
    text: str


def _me(account: Account) -> Me:
    return Me(
        user_id=account.user_id,
        display_name=account.display_name,
        role=account.role.value,
        department=account.department,
        must_change_password=account.must_change_password,
        is_demo=account.is_demo,
    )


def _signed(account: Account, event) -> AuditEntry:
    return AuditEntry(account.user_id, event, account.role.value, account.department)


def _too_many(seconds: int, message: str) -> HTTPException:
    return HTTPException(429, message, headers={"Retry-After": str(seconds)})


def create_app(
    *,
    users: UserStore,
    asking: AskService,
    audit: AuditLog,
    usage: Usage | None = None,
    lens: Lens | None = None,
    retriever: Retriever | None = None,
    daily_limit: int = 40,
    library: DocumentLibrary | None = None,
    jwt_secret: str,
    token_minutes: int = 60,
    cookie_secure: bool = True,
    allowed_origins: Iterable[str] = (),
    docs: bool = False,
    login_limiter: RateLimiter | None = None,
    ask_limiter: RateLimiter | None = None,
    metrics: ops.Metrics | None = None,
    checks: dict[str, Callable[[], object]] | None = None,
    metrics_token: str | None = None,
    proxy_hops: int = 0,
    demo_password: str | None = None,
    demo_daily_questions: int = 10,
) -> FastAPI:
    if len(jwt_secret) < 32:
        raise ValueError("JWT_SECRET must be at least 32 characters")
    origins = frozenset(allowed_origins)
    logins = login_limiter or RateLimiter(limit=5, window_seconds=300)
    questions = ask_limiter or RateLimiter(limit=8, window_seconds=60)

    app = FastAPI(
        title="TraceVault API",
        docs_url="/api/docs" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in _SAFE_METHODS and origin:
            same_site = urlsplit(origin).netloc == request.headers.get("host")
            if not same_site and origin not in origins:
                return JSONResponse({"detail": "Request from an unknown website."}, 403)
        return await call_next(request)

    metrics = metrics or ops.Metrics()
    ops.install(app, metrics, hsts=cookie_secure, checks=checks, metrics_token=metrics_token)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # The default reply repeats what was sent, which could include a password.
        details = [{"field": str(e["loc"][-1]), "problem": e["msg"]} for e in exc.errors()]
        return JSONResponse({"detail": details}, 422)

    @app.exception_handler(QuotaError)
    async def out_of_quota(request: Request, exc: QuotaError):
        log.warning("%s", exc)
        return JSONResponse({"detail": "The free AI limit is used up. Try again later."}, 429)

    @app.exception_handler(LLMError)
    async def model_failed(request: Request, exc: LLMError):
        log.error("%s", exc)
        return JSONResponse({"detail": "The AI service could not answer. Try again."}, 502)

    async def unavailable(request: Request, exc: Exception):
        log.error("a backing service failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "The service is temporarily unavailable."}, 503)

    for error in (UserStoreError, ResponseHandlingException, UnexpectedResponse):
        app.add_exception_handler(error, unavailable)

    def current_account(request: Request) -> Account:
        claims = read_token(jwt_secret, request.cookies.get(COOKIE, ""))
        if claims:
            user_id, version = claims
            account = users.get(user_id)
            if account and account.is_active and account.token_version == version:
                return account
        raise HTTPException(401, "Please sign in.")

    def signed_in(account: Annotated[Account, Depends(current_account)]) -> Account:
        if account.must_change_password:
            raise HTTPException(403, "Choose a new password first.")
        return account

    def current_admin(account: Annotated[Account, Depends(signed_in)]) -> Account:
        if account.role is not Role.ADMIN:
            raise HTTPException(403, "Only administrators can do this.")
        return account

    # Anyone with a valid session, even one that must still choose a password.
    Session = Annotated[Account, Depends(current_account)]
    Signed = Annotated[Account, Depends(signed_in)]
    Admin = Annotated[Account, Depends(current_admin)]

    def current_writer(account: Admin) -> Account:
        if account.is_demo:
            raise HTTPException(
                403, "This is a read-only demo account, so it cannot change anything."
            )
        return account

    Writer = Annotated[Account, Depends(current_writer)]

    @app.get("/api/demo")
    def demo() -> dict:
        """What the sign-in page needs to show the demo accounts. The password is public."""
        if not demo_password:
            return {"enabled": False}
        return {
            "enabled": True,
            "password": demo_password,
            "people": [
                {
                    "username": p.user_id,
                    "name": p.display_name,
                    "job": p.job,
                    "sees": p.sees,
                }
                for p in DEMO_PEOPLE
            ],
            "daily_questions": demo_daily_questions,
        }

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/auth/login")
    def login(body: LoginBody, request: Request, response: Response) -> Me:
        username = body.username.strip().lower()
        key = f"{ops.client_address(request, proxy_hops)}|{username}"
        wait = logins.hit(key)
        if wait is not None:
            raise _too_many(wait, "Too many attempts. Wait a few minutes.")
        account = users.get(username)
        ok = verify_password(body.password, account.password_hash if account else None)
        if not ok or account is None or not account.is_active:
            log.warning("failed login")
            # Only real account names are written down: people type passwords in this box.
            audit.record(AuditEntry(account.user_id if account else "unknown name", "login_failed"))
            raise HTTPException(401, "Wrong username or password.")
        logins.reset(key)
        token = create_token(jwt_secret, account.user_id, account.token_version, token_minutes)
        response.set_cookie(
            COOKIE,
            token,
            max_age=token_minutes * 60,
            httponly=True,
            secure=cookie_secure,
            samesite="strict",
            path="/api",
        )
        log.info("login: %s", account.user_id)
        audit.record(_signed(account, "login"))
        return _me(account)

    @app.post("/api/auth/logout", status_code=204)
    def logout(account: Session, response: Response) -> None:
        users.revoke_tokens(account.user_id)  # a copied token stops working too
        audit.record(_signed(account, "logout"))
        response.delete_cookie(
            COOKIE, path="/api", secure=cookie_secure, httponly=True, samesite="strict"
        )

    @app.get("/api/auth/me")
    def me(account: Session) -> Me:
        return _me(account)

    @app.post("/api/auth/password")
    def change_password(body: PasswordBody, account: Session, response: Response) -> Me:
        if account.is_demo:
            raise HTTPException(403, "Demo accounts share a password, so it cannot be changed.")
        # Someone holding a stolen session must not be able to guess the current password.
        wait = logins.hit(f"password|{account.user_id}")
        if wait is not None:
            raise _too_many(wait, "Too many attempts. Wait a few minutes.")
        if not verify_password(body.current_password, account.password_hash):
            raise HTTPException(400, "Your current password is wrong.")
        problem = password_problem(body.new_password, account.user_id)
        if problem is None and body.new_password == body.current_password:
            problem = "Choose a password you have not used here."
        if problem:
            raise HTTPException(400, problem)
        changed = users.change(
            account.user_id,
            password_hash=hash_password(body.new_password),
            must_change_password=False,
        )
        if changed is None:
            raise HTTPException(401, "Please sign in.")
        logins.reset(f"password|{account.user_id}")
        # Changing a password ends every session, so this one gets a fresh token.
        token = create_token(jwt_secret, changed.user_id, changed.token_version, token_minutes)
        response.set_cookie(
            COOKIE,
            token,
            max_age=token_minutes * 60,
            httponly=True,
            secure=cookie_secure,
            samesite="strict",
            path="/api",
        )
        audit.record(_signed(changed, "password_changed"))
        return _me(changed)

    @app.post("/api/ask")
    def ask(body: AskBody, account: Signed) -> AskOut:
        wait = questions.hit(account.user_id)
        if wait is not None:
            raise _too_many(wait, "Too many questions. Wait a moment.")
        if (
            account.is_demo
            and (usage or MemoryUsage()).used_today(account.user_id) >= demo_daily_questions
        ):
            raise HTTPException(
                429, "The demo allows a few questions a day per account. Try again tomorrow."
            )
        try:
            answer = asking.ask(body.question, account.user, body.mode)
        except DailyLimit:
            raise HTTPException(
                429, "You have used today's questions. Try again tomorrow."
            ) from None
        return AskOut(
            answer=answer.text,
            abstained=answer.abstained,
            citations=[
                CitationOut(number=c.number, doc_id=c.doc_id, title=c.title)
                for c in answer.citations
            ],
            steps=[StepOut(**vars(step)) for step in answer.steps],
            blocked=answer.blocked,
        )

    @app.get("/api/audit")
    def audit_log(account: Admin, view: View = "all") -> list[AuditOut]:
        return [
            AuditOut(**{name: getattr(entry, name) for name in AuditOut.model_fields})
            for entry in audit.recent(view, limit=200)
        ]

    admin.register(
        app,
        Admin,
        Writer,
        users=users,
        audit=audit,
        usage=usage or MemoryUsage(),
        lens=lens,
        retriever=retriever,
        limiter=questions,
        daily_limit=daily_limit,
        metrics=metrics,
    )

    if library is not None:

        @app.get("/api/documents")
        def documents(account: Signed) -> list[DocumentOut]:
            return [DocumentOut(**vars(info)) for info in library.list(account.user)]

        @app.get("/api/documents/{doc_id}")
        def document(
            doc_id: Annotated[str, PathParam(pattern=r"^[A-Z]{2,4}-\d{3}$")], account: Signed
        ) -> DocumentDetail:
            found = library.get(account.user, doc_id)
            if found is None:
                # Same reply for "no such document" and "not allowed".
                raise HTTPException(404, "Document not found.")
            info, text = found
            return DocumentDetail(**vars(info), text=text)

    return app
