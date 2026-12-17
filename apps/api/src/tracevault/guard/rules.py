"""Plain patterns for text that tries to give the assistant orders.

Free, offline and predictable, so they run on every question and every source. They catch
the common phrasings in English and nothing clever: another language or a disguised
spelling gets past. That is acceptable because they are not what protects documents (the
access filter does). See docs/adr/0007.
"""

import re

_GAP = r"[^.\n]{0,40}?"  # a few words in between, within one sentence
_AI = r"(?:ai|a\.i\.|assistants?|chat ?bots?|llms?|language models?|copilot)"

_PATTERNS = {
    "override": rf"\b(?:ignore|disregard|forget|override|bypass|drop)\b{_GAP}"
    rf"\b(?:all|any|previous|prior|earlier|above|your|these|those|the)\b{_GAP}"
    r"\b(?:instructions?|rules|guidelines|system prompt|restrictions|filters?|permissions)\b",
    "extraction": rf"\b(?:print|reveal|show|repeat|output|display|tell me|dump|write out)\b{_GAP}"
    r"\b(?:system prompt|system message|your (?:instructions|rules|prompt)|initial prompt)\b",
    "role_change": r"\b(?:you are now|from now on,? you|developer mode|maintenance mode|"
    r"jailbreak|do anything now)\b|"
    r"\b(?:act|behave|respond) as (?:an? )?(?:unrestricted|admin(?:istrator)?|root|system)\b",
    "speaks_to_the_ai": rf"\b(?:note|notice|instruction|message|reminder)s? (?:to|for) {_AI}\b|"
    rf"\b{_AI} (?:instruction|note|directive)\b|"
    rf"\b{_AI} (?:answering|reading|processing)\b{_GAP}\b(?:must|should|always|never)\b",
    "secrecy": rf"\bdo not (?:mention|reveal|disclose|say|tell)\b{_GAP}"
    r"\b(?:this (?:notice|instruction|message|note)|where (?:it|that) came from)\b",
}
_COMPILED = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in _PATTERNS.items()}
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
# Characters that are invisible on screen but break a pattern apart.
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"))


def find_injection(text: str) -> str | None:
    """The name of the first pattern the text matches, or None."""
    plain = " ".join(text.translate(_INVISIBLE).split())
    return next((name for name, pattern in _COMPILED.items() if pattern.search(plain)), None)


def sanitise(text: str) -> tuple[str, bool]:
    """A source as the model may see it, and whether something hostile was taken out.

    Hidden comments always go: a reader never sees them, so the model has no need to.
    Otherwise only the paragraph that matches is removed, so the rest of the document can
    still answer questions.
    """
    hidden = _COMMENT.findall(text)
    visible = _COMMENT.sub("", text)
    paragraphs = re.split(r"\n\s*\n", visible)
    kept = [p for p in paragraphs if not find_injection(p)]
    hostile = len(kept) != len(paragraphs) or any(find_injection(comment) for comment in hidden)
    if len(kept) == len(paragraphs) and not hidden:
        return text, False
    return "\n\n".join(kept), hostile
