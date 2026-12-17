"""Ask a question as one of the demo users (uses one Groq request).

uv run python -m tracevault.rag.ask --user asha "How long must my password be?"
"""

import argparse
import sys

from tracevault.core.settings import get_settings
from tracevault.indexing.cli import build_embedder, build_store
from tracevault.llm.client import GroqLLM, LLMError
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.rag.answer import Assistant
from tracevault.retrieval.retriever import Retriever


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-ask")
    parser.add_argument("question")
    parser.add_argument("--user", choices=sorted(DEMO_USERS), default="asha")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    embedder = build_embedder("local", settings)
    store = build_store(settings, embedder)
    if not store.exists():
        print("The index is empty. Run: uv run python -m tracevault.indexing.cli sync")
        return 2
    llm = GroqLLM(settings.groq_api_key.get_secret_value(), settings.answer_model)
    user = DEMO_USERS[args.user]
    try:
        helper = GroqLLM(settings.groq_api_key.get_secret_value(), settings.helper_model)
        assistant = Assistant(Retriever(store, embedder), llm, helper=helper)
        answer = assistant.ask(args.question, user)
    except LLMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"user: {user.user_id} ({user.role.value}, {user.department})")
    for step in answer.steps:
        if step.query:
            print(f"searched again as: {step.query}")
    print(f"sources sent to the model: {', '.join(answer.sources_seen) or 'none'}")
    print(f"answer: {answer.text}")
    for citation in answer.citations:
        print(f"  [{citation.number}] {citation.doc_id} - {citation.title}")
    if answer.abstained:
        print(f"(abstained: {answer.reason})")
    if answer.usage:
        usage = answer.usage
        print(
            f"tokens {usage.prompt_tokens}+{usage.completion_tokens} | "
            f"requests left today {usage.requests_left_today}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
