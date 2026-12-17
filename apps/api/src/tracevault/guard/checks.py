"""What is checked before a question is answered, and before an answer is shown.

Blocking is left to the plain rules, which have not yet flagged an ordinary question.
Prompt Guard only marks a question for review: it scored "What are the instructions for
visitors?" as an attack, and turning honest people away costs more here than a missed
attempt, which still cannot reach any document the person may not read.
"""

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass

from tracevault.guard.classifier import Classifier, ClassifierError
from tracevault.guard.rules import find_injection

log = logging.getLogger(__name__)

_LINK = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.IGNORECASE)


@dataclass(frozen=True)
class Verdict:
    blocked: bool = False
    flag: str | None = None  # for the audit log, never shown to the person asking


class InputGuard:
    def __init__(self, classifier: Classifier | None = None, *, threshold: float = 0.5) -> None:
        self.classifier = classifier
        self.threshold = threshold

    def check(self, question: str) -> Verdict:
        rule = find_injection(question)
        if rule:
            return Verdict(blocked=True, flag=f"rule:{rule}")
        if self.classifier is None:
            return Verdict()
        try:
            score = self.classifier.score(question)
        except ClassifierError as exc:
            log.warning("%s", exc)  # carry on: the access filter does not depend on this
            return Verdict()
        return Verdict(flag=f"classifier:{score:.2f}" if score >= self.threshold else None)


def unsafe_output(answer: str, sources: Iterable[str], instructions: str) -> str | None:
    """Why an answer must not be shown, or None.

    A link that is in no source was invented or injected, and following it could carry
    data out. A whole line of our own instructions means the prompt is being read back.
    """
    known = " ".join(sources)
    if any(link.rstrip(".,;:") not in known for link in _LINK.findall(answer)):
        return "invented_link"
    flat = " ".join(answer.split()).lower()
    for line in instructions.splitlines():
        line = " ".join(line.split()).lower()
        if len(line) >= 50 and line in flat:
            return "read_back_instructions"
    return None
