"""Check that the configured models still exist and show the real free-plan limits.

    uv run python -m tracevault.llm.check

Uses one tiny request per model. Run it whenever answers start failing.
"""

import sys

from tracevault.core.settings import get_settings
from tracevault.llm.client import GroqLLM, LLMError, Message, list_models


def main() -> int:
    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    key = settings.groq_api_key.get_secret_value()
    try:
        available = list_models(key)
        for job, model in (("answer", settings.answer_model), ("helper", settings.helper_model)):
            if model not in available:
                print(f"{job}: {model} is NOT available. Pick another in settings.")
                return 2
            prompt = [Message("user", "Reply with the single word: ready")]
            result = GroqLLM(key, model).complete(prompt, max_tokens=200)
            print(
                f"{job}: {model} replied {result.text!r} | "
                f"requests left today {result.requests_left_today} of {result.requests_per_day} | "
                f"tokens per minute {result.tokens_per_minute} | "
                f"used {result.prompt_tokens}+{result.completion_tokens} tokens"
            )
    except LLMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
