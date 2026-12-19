"""Role lens: the same question, asked as several different people.

Shows which documents each person would be given, and optionally what each would be told.
Only administrators can use it, since it reveals what others can read.
"""

from dataclasses import dataclass

from tracevault.db.users import Account
from tracevault.llm.client import LLMError
from tracevault.rag.answer import Answer, Assistant
from tracevault.retrieval.retriever import Retriever


@dataclass(frozen=True)
class LensDoc:
    doc_id: str
    title: str
    access_level: str


@dataclass(frozen=True)
class LensView:
    account: Account
    documents: tuple[LensDoc, ...]
    answer: Answer | None = None
    problem: str | None = None


class Lens:
    def __init__(self, retriever: Retriever, assistant: Assistant) -> None:
        self.retriever = retriever
        self.assistant = assistant

    def compare(
        self, question: str, accounts: list[Account], *, answers: bool = False
    ) -> list[LensView]:
        views = []
        for account in accounts:
            found = self.retriever.search(question, account.user)
            documents = tuple(LensDoc(s.doc_id, s.title, s.access_level) for s in found)
            answer, problem = None, None
            if answers:
                try:
                    answer = self.assistant.ask(question, account.user)
                except LLMError:
                    problem = "The AI service could not answer this one."
            views.append(LensView(account, documents, answer, problem))
        return views
