"""Application settings, read from environment variables or the project's .env file.

Secrets use SecretStr, so printing or logging a Settings object shows
'**********' instead of the real key.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_env_file(start: Path | None = None) -> Path | None:
    """Nearest .env, looking in the working folder, then each parent, then next to this file."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents, *Path(__file__).resolve().parents):
        candidate = folder / ".env"
        if candidate.is_file():
            return candidate
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file_encoding="utf-8", extra="ignore")

    qdrant_url: str = (
        "http://127.0.0.1:6333"  # Qdrant Cloud: https://<cluster>.cloud.qdrant.io:6333
    )
    qdrant_api_key: SecretStr | None = None
    # Build the search index inside this process at start-up (about 3 seconds for the whole
    # library) instead of using a Qdrant server. For hosting that has no free vector database.
    # Nothing is stored: the index is rebuilt from data/corpus on every start.
    embedded_index: bool = False

    # The embedding model runs on this machine (free). The name is pinned: vectors from two
    # different models (or versions) cannot be compared, so it must never change silently.
    # Each model gets its own Qdrant collection.
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
    model_cache_dir: str | None = None  # where the model files are kept; default: next to the code
    local_embedding_dimensions: int = 384
    collection_prefix: str = "tracevault"

    # LLM (Groq free plan). The strong model writes answers; the small one does short helper
    # jobs (grading, rewriting). Groq counts limits per model, so splitting the work also
    # gives each job its own daily quota.
    groq_api_key: SecretStr | None = None
    answer_model: str = "openai/gpt-oss-120b"
    helper_model: str = "openai/gpt-oss-20b"
    guard_model: str = "meta-llama/llama-prompt-guard-2-86m"  # flags questions for review
    daily_questions_per_user: int = 40  # one person must not use up the free daily quota

    # Postgres holds the user accounts.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "tracevault"
    postgres_password: SecretStr | None = None
    postgres_db: str = "tracevault"
    # A hosted database (Neon) gives one address instead of the five settings above.
    database_url: SecretStr | None = None

    # Login. The secret signs session tokens: anyone who has it can pose as any user.
    jwt_secret: SecretStr | None = None
    access_token_minutes: int = 60
    cookie_secure: bool = True  # turn off only for plain-http local development
    allowed_origins: str = "http://localhost:5173"  # comma separated; the web app's address
    api_docs: bool = False  # the interactive /docs page

    # Running in public.
    web_dir: str | None = None  # the built web app, served by this same server
    log_json: bool = False  # one JSON object per log line, for hosting dashboards
    metrics_token: SecretStr | None = None  # lets a monitoring service read /api/metrics
    # How many proxies sit in front of the server and add to X-Forwarded-For (0 = none). Only
    # then is the visitor's address read from it, so a made-up header cannot dodge the limits.
    proxy_hops: int = 0
    # Demo accounts for visitors (db/demo.py). Setting a password turns them on, and the sign-in
    # page then shows it: it is published on purpose, so these accounts are read-only.
    demo_password: SecretStr | None = None
    demo_daily_questions: int = 10  # per demo account, so recruiters cannot drain the AI quota
    # The first administrator of a new deployment (see db/bootstrap.py). Delete after use.
    bootstrap_admin_user: str | None = None
    bootstrap_admin_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=find_env_file())  # type: ignore[call-arg]
