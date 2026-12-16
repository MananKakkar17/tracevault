"""The scorer's arithmetic, and a check that the golden questions are themselves correct."""

from tracevault.evals.retrieval import Case, evaluate, gate, load_golden
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import Document
from tracevault.policy.rules import can_read

DOCS = {d.meta.doc_id: d.meta for d in load_corpus(DEFAULT_ROOT)}


def readable(user: str, doc_id: str) -> bool:
    meta = DOCS[doc_id]
    return can_read(DEMO_USERS[user], Document(doc_id, meta.department, meta.access_level))


def test_every_golden_question_is_consistent_with_the_access_rules():
    cases, _ = load_golden()
    assert len({c.id for c in cases}) == len(cases), "ids are unique"
    for case in cases:
        assert case.expect or case.forbid, case.id
        for doc_id in case.expect:
            assert readable(case.user, doc_id), f"{case.id}: {case.user} cannot read {doc_id}"
            assert DOCS[doc_id].status == "current", f"{case.id}: expects an old version"
        for doc_id in case.forbid:
            assert not readable(case.user, doc_id), f"{case.id}: {doc_id} is in fact allowed"


def scripted(answers: dict[str, list[str]]):
    return lambda question, user: answers[question]


def test_recall_rank_and_context_are_computed():
    cases = [
        Case("A", "x", "asha", "first", expect=("D1",)),
        Case("B", "x", "asha", "third", expect=("D1",)),
        Case("C", "x", "asha", "missing", expect=("D1",)),
        Case("D", "x", "asha", "half", expect=("D1", "D2")),
    ]
    search = scripted(
        {
            "first": ["D1", "D9"],
            "third": ["D8", "D9", "D1"],
            "missing": ["D9"],
            "half": ["D2", "D7"],
        }
    )
    sent = scripted({"first": ["D1"], "third": [], "missing": [], "half": ["D2"]})
    report = evaluate(cases, search, superseded=set(), context=sent)
    assert [r.recall_at_5 for r in report.results] == [1.0, 1.0, 0.0, 0.5]
    assert [r.reciprocal_rank for r in report.results] == [1.0, 1 / 3, 0.0, 1.0]
    assert [r.in_context for r in report.results] == [1.0, 0.0, 0.0, 0.5]


def test_leaks_and_outdated_documents_are_counted_even_far_down_the_list():
    case = Case("A", "access_denied", "asha", "q", forbid=("SECRET",))
    ranked = ["D1", "D2", "D3", "D4", "D5", "D6", "OLD", "SECRET"]
    report = evaluate([case], scripted({"q": ranked}), superseded={"OLD"})
    assert (report.leaks, report.outdated) == (1, 1)
    assert report.results[0].recall_at_5 is None, "nothing is expected, so no score"


def test_the_gate_fails_on_low_scores_or_any_leak():
    good = Case("A", "x", "asha", "good", expect=("D1",))
    bad = Case("B", "x", "asha", "bad", forbid=("SECRET",))
    fine = evaluate([good], scripted({"good": ["D1"]}), set())
    assert gate(fine, {"recall_at_5": 0.9}) == []
    low = evaluate([good], scripted({"good": ["D2"]}), set())
    assert "recall_at_5" in gate(low, {"recall_at_5": 0.9})[0]
    leaky = evaluate([good, bad], scripted({"good": ["D1"], "bad": ["SECRET"]}), set())
    assert "forbidden" in gate(leaky, {"recall_at_5": 0.9})[0]
