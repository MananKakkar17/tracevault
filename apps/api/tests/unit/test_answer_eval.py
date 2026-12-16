"""The answer checker, and a check that its cases agree with the access rules."""

from tracevault.evals.answers import AnswerCase, check, load_cases
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import Document
from tracevault.policy.rules import can_read
from tracevault.rag.answer import Answer, Citation


def test_cases_only_ask_users_to_cite_documents_they_may_read():
    docs = {d.meta.doc_id: d.meta for d in load_corpus(DEFAULT_ROOT)}
    cases = load_cases()
    assert len({c.id for c in cases}) == len(cases)
    for case in cases:
        assert case.abstain != bool(case.cites), f"{case.id}: abstain or cite, not both"
        if case.cites:
            meta = docs[case.cites]
            document = Document(meta.doc_id, meta.department, meta.access_level)
            assert can_read(DEMO_USERS[case.user], document), case.id
            assert meta.status == "current", case.id


def test_the_checker_reports_each_kind_of_failure():
    case = AnswerCase("X", "asha", "q", cites="A-1", includes=("14",), excludes=("secret",))
    good = Answer("It is 14 [1].", (Citation(1, "A-1", "t"),))
    assert check(case, good) == []
    bad = Answer("A SECRET value [1].", (Citation(1, "B-2", "t"),))
    assert check(case, bad) == ["does not cite A-1", "missing '14'", "contains 'secret'"]
    assert "abstained but should not" in check(case, Answer("no", abstained=True))
    assert check(AnswerCase("Y", "asha", "q", abstain=True), good) == ["should have abstained"]
