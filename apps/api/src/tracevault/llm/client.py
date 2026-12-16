"""One interface for language models, with a Groq implementation and a fake one for tests.

The rest of the app only knows LLMProvider, so changing provider or model means changing
this file and the settings, nothing else.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
_RETRYABLE = frozenset({429, 500, 502, 503})


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    requests_left_today: int | None = None
    requests_per_day: int | None = None
    tokens_per_minute: int | None = None


class LLMError(RuntimeError):
    """The model call failed. The message is safe to log: it never contains the key."""


class QuotaError(LLMError):
    """The free-plan limit is used up and waiting a few seconds will not help."""


class LLMProvider(Protocol):
    model: str

    def complete(self, messages: Sequence[Message], *, max_tokens: int = 1024) -> LLMResult: ...


def _header_int(response: httpx.Response, name: str) -> int | None:
    try:
        return int(response.headers[name])
    except (KeyError, ValueError):
        return None


class GroqLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        reasoning_effort: str | None = "low",
        temperature: float = 0.0,
        client: httpx.Client | None = None,
        max_retries: int = 3,
        max_wait: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self._api_key = api_key
        # gpt-oss models "think" before answering and those tokens count against the limits.
        self._reasoning_effort = reasoning_effort
        self._temperature = temperature  # 0 = as repeatable as possible, which evals need
        self._client = client or httpx.Client(timeout=60)
        self._max_retries = max_retries
        self._max_wait = max_wait
        self._sleep = sleep

    def complete(self, messages: Sequence[Message], *, max_tokens: int = 1024) -> LLMResult:
        body: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": self._temperature,
            "max_completion_tokens": max_tokens,
        }
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort

        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(
                    f"{GROQ_BASE_URL}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=body,
                )
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise LLMError(f"could not reach Groq ({type(exc).__name__})") from None
                self._sleep(min(2.0**attempt, self._max_wait))
                continue

            if response.status_code == 200:
                return self._parse(response)
            if response.status_code in _RETRYABLE:
                wait = self._retry_after(response, attempt)
                if wait > self._max_wait:
                    raise QuotaError(
                        f"Groq limit reached for {self.model}; try again in {int(wait)} seconds"
                    )
                if attempt < self._max_retries:
                    self._sleep(wait)
                    continue
                if response.status_code == 429:
                    raise QuotaError(f"Groq is still rate limiting {self.model} (429)")
            raise LLMError(self._explain(response))
        raise LLMError("the model call failed")  # pragma: no cover

    @staticmethod
    def _retry_after(response: httpx.Response, attempt: int) -> float:
        try:
            return max(float(response.headers["retry-after"]), 0.0)
        except (KeyError, ValueError):
            return 2.0**attempt

    def _parse(self, response: httpx.Response) -> LLMResult:
        data = response.json()
        choice = data["choices"][0]
        text = (choice["message"].get("content") or "").strip()
        if not text:
            # Usually the token budget was spent on reasoning before any answer appeared.
            raise LLMError(
                f"{self.model} returned an empty answer "
                f"(finish reason: {choice.get('finish_reason')}); raise max_tokens"
            )
        usage = data.get("usage", {})
        return LLMResult(
            text=text,
            model=data.get("model", self.model),
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            requests_left_today=_header_int(response, "x-ratelimit-remaining-requests"),
            requests_per_day=_header_int(response, "x-ratelimit-limit-requests"),
            tokens_per_minute=_header_int(response, "x-ratelimit-limit-tokens"),
        )

    def _explain(self, response: httpx.Response) -> str:
        if response.status_code == 401:
            return "Groq rejected the API key (401). Check GROQ_API_KEY in .env."
        if response.status_code == 404:
            return f"Groq does not offer {self.model} any more (404). Pick another model."
        if response.status_code == 413:
            return "The request is too large for the free plan (413). Send less context."
        return f"Groq returned HTTP {response.status_code}: {response.text[:200]}"


class FakeLLM:
    """Scripted answers for tests: no network, no quota. Records what it was asked."""

    model = "fake-llm"

    def __init__(self, *answers: str) -> None:
        self._answers = list(answers) or ["ok"]
        self.calls: list[list[Message]] = []

    def complete(self, messages: Sequence[Message], *, max_tokens: int = 1024) -> LLMResult:
        self.calls.append(list(messages))
        text = self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]
        return LLMResult(text=text, model=self.model, prompt_tokens=0, completion_tokens=0)


def list_models(api_key: str, client: httpx.Client | None = None) -> set[str]:
    """Ids of the models this key can use right now (does not use up chat quota)."""
    http = client or httpx.Client(timeout=30)
    try:
        response = http.get(
            f"{GROQ_BASE_URL}/models", headers={"Authorization": f"Bearer {api_key}"}
        )
    except httpx.TransportError as exc:
        raise LLMError(f"could not reach Groq ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise LLMError(f"Groq returned HTTP {response.status_code} when listing models")
    return {model["id"] for model in response.json()["data"] if model.get("active", True)}
