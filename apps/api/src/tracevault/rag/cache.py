"""A small answer cache that cannot hand one person what only another may read.

- **Exact questions only.** "salary band for level L3" and "... L4" look more alike to an
  embedding model (0.92) than two wordings of one question (0.78 to 0.90), so a
  "similar question" cache would serve wrong answers. See docs/adr/0007.
- **Scoped by access.** The key includes role and department, which decide what can be read.
- **Checked on every use.** The documents behind a stored answer must still be readable by
  this person and unchanged. A newly added document is only noticed when the entry expires.
"""

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from tracevault.policy.models import User
from tracevault.rag.answer import Answer

Fingerprint = frozenset[tuple[str, str, str]]  # (document, content version, access version)


class Fingerprinter(Protocol):
    def fingerprint(self, user: User, doc_ids: tuple[str, ...]) -> Fingerprint: ...


@dataclass(frozen=True)
class _Entry:
    answer: Answer
    documents: Fingerprint
    expires: float


def cache_key(question: str, user: User) -> tuple[str, str, str]:
    words = " ".join(question.split()).rstrip("?!. ").casefold()
    return (user.role.value, user.department, words)


class AnswerCache:
    def __init__(
        self,
        documents: Fingerprinter,
        *,
        seconds: float = 600,
        size: int = 500,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.documents = documents
        self.seconds = seconds
        self.size = size
        self._clock = clock
        self._entries: OrderedDict[tuple[str, str, str], _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, question: str, user: User) -> Answer | None:
        key = cache_key(question, user)
        with self._lock:
            entry = self._entries.get(key)
        if entry is None:
            return None
        fresh = entry.expires > self._clock()
        if fresh and self.documents.fingerprint(user, entry.answer.sources_seen) == entry.documents:
            return entry.answer
        with self._lock:
            self._entries.pop(key, None)
        return None

    def put(self, question: str, user: User, answer: Answer) -> None:
        # Only real answers are worth keeping. A refusal or "not found" is asked again.
        if answer.abstained or answer.blocked or not answer.sources_seen:
            return
        entry = _Entry(
            answer,
            self.documents.fingerprint(user, answer.sources_seen),
            self._clock() + self.seconds,
        )
        with self._lock:
            self._entries[cache_key(question, user)] = entry
            self._entries.move_to_end(cache_key(question, user))
            while len(self._entries) > self.size:
                self._entries.popitem(last=False)
