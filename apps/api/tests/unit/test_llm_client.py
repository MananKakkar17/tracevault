"""The Groq client against a pretend server: no network, no quota."""

import json

import httpx
import pytest

from tracevault.llm.client import (
    FakeLLM,
    GroqLLM,
    LLMError,
    Message,
    QuotaError,
    list_models,
)

KEY = "test-key-must-not-leak"
ASK = [Message("system", "Answer briefly."), Message("user", "Hello?")]


class Pretend:
    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.bodies: list[dict] = []
        self.sleeps: list[float] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        if request.content:
            self.bodies.append(json.loads(request.content))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]

    def llm(self, **options) -> GroqLLM:
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return GroqLLM(
            KEY, "openai/gpt-oss-120b", client=client, sleep=self.sleeps.append, **options
        )


def reply(text: str = "Hi.", finish: str = "stop", headers: dict | None = None) -> httpx.Response:
    return httpx.Response(
        200,
        headers=headers or {},
        json={
            "model": "openai/gpt-oss-120b",
            "choices": [{"message": {"content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        },
    )


def test_sends_the_messages_and_reads_answer_usage_and_limits():
    headers = {
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "99",
        "x-ratelimit-limit-tokens": "8000",
    }
    pretend = Pretend(reply(headers=headers))
    result = pretend.llm().complete(ASK, max_tokens=50)

    assert result.text == "Hi."
    assert (result.prompt_tokens, result.completion_tokens) == (12, 3)
    assert (result.requests_left_today, result.requests_per_day) == (99, 100)
    assert result.tokens_per_minute == 8000
    body = pretend.bodies[0]
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["temperature"] == 0.0 and body["max_completion_tokens"] == 50
    assert body["reasoning_effort"] == "low"


def test_a_short_rate_limit_is_waited_out():
    pretend = Pretend(httpx.Response(429, headers={"retry-after": "4"}), reply())
    assert pretend.llm().complete(ASK).text == "Hi."
    assert pretend.sleeps == [4.0]


def test_a_used_up_daily_limit_fails_at_once_instead_of_hanging():
    pretend = Pretend(httpx.Response(429, headers={"retry-after": "3600"}))
    with pytest.raises(QuotaError, match="3600"):
        pretend.llm().complete(ASK)
    assert pretend.sleeps == [] and len(pretend.bodies) == 1


def test_repeated_rate_limits_end_in_a_quota_error():
    pretend = Pretend(httpx.Response(429, headers={"retry-after": "1"}))
    with pytest.raises(QuotaError):
        pretend.llm(max_retries=2).complete(ASK)
    assert len(pretend.bodies) == 3


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, "GROQ_API_KEY"), (404, "Pick another model"), (413, "too large")],
)
def test_common_failures_have_clear_messages_without_the_key(status, expected):
    pretend = Pretend(httpx.Response(status, json={"error": {"message": "nope"}}))
    with pytest.raises(LLMError) as error:
        pretend.llm().complete(ASK)
    assert expected in str(error.value) and KEY not in str(error.value)
    assert len(pretend.bodies) == 1, "not retried"


def test_an_empty_answer_is_an_error_not_a_blank_reply():
    pretend = Pretend(reply(text="", finish="length"))
    with pytest.raises(LLMError, match="max_tokens"):
        pretend.llm().complete(ASK)


def test_list_models_returns_only_active_ids():
    data = [{"id": "a", "active": True}, {"id": "b", "active": False}]
    pretend = Pretend(httpx.Response(200, json={"data": data}))
    client = httpx.Client(transport=httpx.MockTransport(pretend.handler))
    assert list_models(KEY, client) == {"a"}


def test_the_fake_llm_records_prompts_and_returns_scripted_answers():
    fake = FakeLLM("first", "second")
    assert [fake.complete(ASK).text for _ in range(3)] == ["first", "second", "second"]
    assert fake.calls[0] == ASK
