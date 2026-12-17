"""Endpoints. `create_app` receives its dependencies, so tests can pass in fakes.

Security choices:
- The session token is in an HttpOnly, SameSite=Strict cookie: page scripts cannot read it.
- The account is loaded from the database on every request; the token only names the user.
- State-changing requests from another website are refused (Origin check).
- Error replies never echo passwords or internal details.
"""

import logging
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from tracevault.auth.limiter import RateLimiter
from tracevault.auth.passwords import verify_password
from tracevault.auth.tokens import create_token, read_token
from tracevault.db.audit import AuditEntry, AuditLog, View
from tracevault.db.users import Account, UserStore, UserStoreError
from tracevault.llm.client import LLMError, QuotaError
from tracevault.policy.models import Role
from tracevault.rag.service import AskService, DailyLimit
from tracevault.retrieval.library import DocumentLibrary

log = logging.getLogger("tracevault.api")

COOKIE = "tv_session"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AskBody(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class Me(BaseModel):
    user_id: str
    display_name: str
    role: str
    department: str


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
    library: DocumentLibrary | None = None,
    jwt_secret: str,
    token_minutes: int = 60,
    cookie_secure: bool = True,
    allowed_origins: Iterable[str] = (),
    docs: bool = False,
    login_limiter: RateLimiter | None = None,
    ask_limiter: RateLimiter | None = None,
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
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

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

    Signed = Annotated[Account, Depends(current_account)]

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/auth/login")
    def login(body: LoginBody, request: Request, response: Response) -> Me:
        username = body.username.strip().lower()
        client = request.client.host if request.client else "unknown"
        key = f"{client}|{username}"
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
    def logout(account: Signed, response: Response) -> None:
        users.revoke_tokens(account.user_id)  # a copied token stops working too
        audit.record(_signed(account, "logout"))
        response.delete_cookie(
            COOKIE, path="/api", secure=cookie_secure, httponly=True, samesite="strict"
        )

    @app.get("/api/auth/me")
    def me(account: Signed) -> Me:
        return _me(account)

    @app.post("/api/ask")
    def ask(body: AskBody, account: Signed) -> AskOut:
        wait = questions.hit(account.user_id)
        if wait is not None:
            raise _too_many(wait, "Too many questions. Wait a moment.")
        try:
            answer = asking.ask(body.question, account.user)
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
    def audit_log(account: Signed, view: View = "all") -> list[AuditOut]:
        if account.role is not Role.ADMIN:
            raise HTTPException(403, "Only administrators can see the audit log.")
        return [
            AuditOut(**{name: getattr(entry, name) for name in AuditOut.model_fields})
            for entry in audit.recent(view, limit=200)
        ]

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
