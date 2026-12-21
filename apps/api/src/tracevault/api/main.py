"""Build the real application from settings.

uv run uvicorn tracevault.api.main:create --factory --port 8000
"""

from pathlib import Path

from fastapi import FastAPI
from psycopg import sql
from psycopg.conninfo import make_conninfo

from tracevault.api.app import create_app
from tracevault.api.ops import configure_logging
from tracevault.api.web import serve_web
from tracevault.core.settings import Settings, get_settings
from tracevault.db.audit import PostgresAudit
from tracevault.db.bootstrap import ensure_first_admin
from tracevault.db.demo import ensure_demo_accounts
from tracevault.db.postgres import run
from tracevault.db.usage import PostgresUsage
from tracevault.db.users import PostgresUsers
from tracevault.guard.checks import InputGuard
from tracevault.guard.classifier import PromptGuard
from tracevault.indexing.cli import build_embedder, build_store, fill_embedded
from tracevault.llm.client import GroqLLM
from tracevault.rag.answer import Assistant
from tracevault.rag.cache import AnswerCache
from tracevault.rag.lens import Lens
from tracevault.rag.service import AskService
from tracevault.retrieval.library import DocumentLibrary
from tracevault.retrieval.retriever import Retriever


def postgres_conninfo(settings: Settings) -> str:
    if settings.database_url is not None:
        return make_conninfo(settings.database_url.get_secret_value(), connect_timeout=5)
    if settings.postgres_password is None:
        raise SystemExit("POSTGRES_PASSWORD is missing from .env")
    return make_conninfo(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        dbname=settings.postgres_db,
        connect_timeout=5,
    )


def require(ok: bool) -> None:
    if not ok:
        raise RuntimeError("check failed")


def create() -> FastAPI:
    settings = get_settings()
    configure_logging(as_json=settings.log_json)
    if settings.jwt_secret is None or settings.groq_api_key is None:
        raise SystemExit("JWT_SECRET and GROQ_API_KEY must be set in .env (see db.seed)")

    embedder = build_embedder("local", settings)
    store = build_store(settings, embedder)
    if settings.embedded_index:
        fill_embedded(store, embedder)
    if not store.exists():
        raise SystemExit("The index is empty. Run: python -m tracevault.indexing.cli sync")
    embedder.embed_query("warm up")  # load the model now, not during the first question
    key = settings.groq_api_key.get_secret_value()
    llm = GroqLLM(key, settings.answer_model)
    # Rewording is a nice-to-have, so it gives up quickly instead of making the user wait.
    helper = GroqLLM(key, settings.helper_model, max_retries=1, max_wait=5)

    retriever = Retriever(store, embedder)
    guard = InputGuard(PromptGuard(key, settings.guard_model))
    conninfo = postgres_conninfo(settings)
    # Each of these adds what an older database is missing, and changes nothing else.
    users = PostgresUsers(conninfo)
    users.ensure_schema()
    ensure_demo_accounts(
        users,
        settings.demo_password.get_secret_value() if settings.demo_password else None,
    )
    ensure_first_admin(
        users,
        settings.bootstrap_admin_user,
        settings.bootstrap_admin_password.get_secret_value()
        if settings.bootstrap_admin_password
        else None,
    )
    audit = PostgresAudit(conninfo)
    audit.ensure_schema()
    usage = PostgresUsage(conninfo)
    usage.ensure_schema()
    assistant = Assistant(retriever, llm, helper=helper, guard=guard)
    asking = AskService(
        assistant,
        audit,
        usage=usage,
        cache=AnswerCache(retriever),
        daily_limit=settings.daily_questions_per_user,
    )

    app = create_app(
        users=users,
        asking=asking,
        audit=audit,
        usage=usage,
        lens=Lens(retriever, assistant),
        retriever=retriever,
        daily_limit=settings.daily_questions_per_user,
        library=DocumentLibrary(store),
        jwt_secret=settings.jwt_secret.get_secret_value(),
        token_minutes=settings.access_token_minutes,
        cookie_secure=settings.cookie_secure,
        allowed_origins=[o.strip() for o in settings.allowed_origins.split(",") if o.strip()],
        docs=settings.api_docs,
        checks={
            "database": lambda: run(conninfo, sql.SQL("SELECT 1")),
            "search index": lambda: require(store.exists()),
        },
        proxy_hops=settings.proxy_hops,
        demo_password=settings.demo_password.get_secret_value() if settings.demo_password else None,
        demo_daily_questions=settings.demo_daily_questions,
        metrics_token=(
            settings.metrics_token.get_secret_value() if settings.metrics_token else None
        ),
    )
    if settings.web_dir:
        serve_web(app, Path(settings.web_dir))
    return app
