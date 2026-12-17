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

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: SecretStr

    # The embedding model runs on this machine (free). The name is pinned: vectors from two
    # different models (or versions) cannot be compared, so it must never change silently.
    # Each model gets its own Qdrant collection.
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"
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

    # Login. The secret signs session tokens: anyone who has it can pose as any user.
    jwt_secret: SecretStr | None = None
    access_token_minutes: int = 60
    cookie_secure: bool = True  # turn off only for plain-http local development
    allowed_origins: str = "http://localhost:5173"  # comma separated; the web app's address
    api_docs: bool = False  # the interactive /docs page


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=find_env_file())  # type: ignore[call-arg]
