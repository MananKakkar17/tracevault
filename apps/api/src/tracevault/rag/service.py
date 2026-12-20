"""Everything that happens around one question: limit, cache, answer, record."""

import time
from dataclasses import replace
from typing import Literal

from tracevault.db.audit import AuditEntry, AuditLog, Outcome
from tracevault.db.usage import MemoryUsage, Usage
from tracevault.llm.client import LLMError
from tracevault.policy.models import User
from tracevault.rag.answer import Answer, Assistant, Step
from tracevault.rag.cache import AnswerCache
from tracevault.rag.research import Researcher

Mode = Literal["quick", "research"]


class DailyLimit(RuntimeError):
    """This person has used up their questions for today."""


class AskService:
    def __init__(
        self,
        assistant: Assistant,
        audit: AuditLog,
        *,
        usage: Usage | None = None,
        cache: AnswerCache | None = None,
        daily_limit: int = 40,
        researcher: Researcher | None = None,
    ) -> None:
        self.assistant = assistant
        self.researcher = researcher or Researcher(assistant)
        self.audit = audit
        self.usage = usage or MemoryUsage()
        self.cache = cache
        self.daily_limit = daily_limit

    def ask(self, question: str, user: User, mode: Mode = "quick") -> Answer:
        research = mode == "research"
        started = time.perf_counter()

        def record(outcome: Outcome, answer: Answer | None = None, *, calls: int = 0) -> None:
            # If this cannot be written the request fails: nothing goes unrecorded.
            self.audit.record(
                AuditEntry(
                    user_id=user.user_id,
                    event="ask",
                    role=user.role.value,
                    department=user.department,
                    question=question,
                    outcome=outcome,
                    documents=answer.sources_seen if answer else (),
                    flags=answer.flags if answer else (),
                    model_calls=calls,
                    detail="research mode" if research else None,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
            )

        # Research answers are never cached: they cost more and the first one should be fresh.
        stored = self.cache.get(question, user) if self.cache and not research else None
        if stored:
            answer = replace(stored, steps=(Step("cache"),), flags=(), model_calls=0)
            record("cached", answer)
            return answer

        if self.usage.used_today(user.user_id) >= self.daily_limit:
            record("limited")
            raise DailyLimit

        try:
            answer = (self.researcher if research else self.assistant).ask(question, user)
        except LLMError:
            self.usage.add(user.user_id)
            record("error", calls=1)
            raise

        if answer.blocked:
            outcome: Outcome = "blocked"
        else:
            outcome = "not_found" if answer.abstained else "answered"
        if answer.model_calls:
            # Research mode asks two models, so it counts as two questions.
            for _ in range(2 if research else 1):
                self.usage.add(user.user_id)
        record(outcome, answer, calls=answer.model_calls)
        if self.cache and not research:
            self.cache.put(question, user, answer)
        return answer
