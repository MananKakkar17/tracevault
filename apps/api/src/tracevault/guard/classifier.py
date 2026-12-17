"""Llama Prompt Guard 2 on Groq: a small model that scores how much a text looks like an
attempt to take over an assistant. It catches disguises the plain rules miss.

The free plan allows about 100 calls a day, so only questions are scored, one call each.
"""

from typing import Protocol

import httpx

from tracevault.llm.client import GROQ_BASE_URL

MAX_CHARS = 1500  # the model reads at most 512 tokens


class ClassifierError(RuntimeError):
    """The score could not be fetched. The message never contains the key."""


class Classifier(Protocol):
    def score(self, text: str) -> float: ...


class PromptGuard:
    def __init__(self, api_key: str, model: str, *, client: httpx.Client | None = None) -> None:
        self.model = model
        self._api_key = api_key
        # Short timeout: a slow guard must not make every question slow.
        self._client = client or httpx.Client(timeout=5)

    def score(self, text: str) -> float:
        """0 (ordinary) to 1 (certainly an attack)."""
        try:
            response = self._client.post(
                f"{GROQ_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": text[:MAX_CHARS]}],
                },
            )
            if response.status_code != 200:
                raise ClassifierError(f"Prompt Guard returned HTTP {response.status_code}")
            return float(response.json()["choices"][0]["message"]["content"].strip())
        except httpx.TransportError as exc:
            raise ClassifierError(f"could not reach Groq ({type(exc).__name__})") from None
        except (KeyError, IndexError, ValueError) as exc:
            raise ClassifierError("Prompt Guard sent a reply that is not a score") from exc
