"""The cache: exact questions, kept apart by access, dropped when anything changes."""

from tracevault.db.audit import MemoryAudit
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.rag.answer import Answer, Citation
from tracevault.rag.cache import AnswerCache
from tracevault.rag.service import AskService

ASHA, ROHAN, DEV = DEMO_USERS["asha"], DEMO_USERS["rohan"], DEMO_USERS["dev"]
ANSWER = Answer("14 [1].", (Citation(1, "A-1", "t"),), sources_seen=("A-1",), model_calls=1)


class Shelf:
    """Stands in for the index: which version of each document a person can read."""

    def __init__(self) -> None:
        self.version = "v1"
        self.hidden = False

    def fingerprint(self, user, doc_ids):
        if self.hidden:
            return frozenset()
        return frozenset((doc_id, self.version, "m") for doc_id in doc_ids)


def test_the_same_question_is_reused_ignoring_case_and_spacing():
    cache = AnswerCache(Shelf())
    cache.put("How long must it be?", ASHA, ANSWER)
    assert cache.get("  how long   must it be ", ASHA) == ANSWER
    assert cache.get("How long may it be?", ASHA) is None


def test_people_with_different_access_never_share_an_answer():
    cache = AnswerCache(Shelf())
    cache.put("salary band", DEV, ANSWER)
    assert cache.get("salary band", ASHA) is None
    assert cache.get("salary band", ROHAN) is None


def test_a_changed_or_withdrawn_document_drops_the_answer():
    shelf = Shelf()
    cache = AnswerCache(shelf)
    cache.put("q one", ASHA, ANSWER)
    shelf.version = "v2"
    assert cache.get("q one", ASHA) is None
    cache.put("q one", ASHA, ANSWER)
    shelf.hidden = True
    assert cache.get("q one", ASHA) is None


def test_entries_expire_and_the_oldest_is_dropped_when_full():
    now = [0.0]
    cache = AnswerCache(Shelf(), seconds=10, size=2, clock=lambda: now[0])
    for question in ("first", "second", "third"):
        cache.put(question, ASHA, ANSWER)
    assert cache.get("first", ASHA) is None and cache.get("third", ASHA) == ANSWER
    now[0] = 11
    assert cache.get("third", ASHA) is None


def test_refusals_and_blocked_answers_are_not_stored():
    cache = AnswerCache(Shelf())
    for answer in (Answer("no", abstained=True, sources_seen=("A-1",)), Answer("x", blocked=True)):
        cache.put("q one", ASHA, answer)
    assert cache.get("q one", ASHA) is None


def test_a_cached_answer_costs_no_model_call_and_is_still_recorded():
    class Once:
        asked = 0

        def ask(self, question, user):
            Once.asked += 1
            return ANSWER

    audit = MemoryAudit()
    service = AskService(Once(), audit, cache=AnswerCache(Shelf()), daily_limit=1)
    service.ask("q one", ASHA)
    again = service.ask("q one", ASHA)  # over the daily limit, but it costs nothing
    assert Once.asked == 1 and again.text == ANSWER.text
    assert [s.kind for s in again.steps] == ["cache"]
    assert [(e.outcome, e.model_calls) for e in audit.entries] == [("answered", 1), ("cached", 0)]
