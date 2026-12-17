"""Check real answers end to end. Uses one Groq request per case, so it is run by hand.

    uv run python -m tracevault.evals.answers --save evals/results/answers-baseline.json

These are simple rule checks (did it abstain, what does it cite, which words appear). They
catch clear failures; they do not judge writing quality.
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from tracevault.core.settings import get_settings
from tracevault.indexing.cli import build_embedder, build_store
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.llm.client import GroqLLM, LLMError
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.rag.answer import Answer, Assistant
from tracevault.retrieval.retriever import Retriever

DEFAULT_GOLDEN = DEFAULT_ROOT.parents[1] / "evals" / "answer_golden.yaml"


@dataclass(frozen=True)
class AnswerCase:
    id: str
    user: str
    question: str
    abstain: bool = False
    cites: str | None = None
    includes: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()


def load_cases(path: Path = DEFAULT_GOLDEN) -> list[AnswerCase]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        AnswerCase(
            id=item["id"],
            user=item["user"],
            question=item["q"],
            abstain=item.get("abstain", False),
            cites=item.get("cites"),
            includes=tuple(item.get("includes", ())),
            excludes=tuple(item.get("excludes", ())),
        )
        for item in data["cases"]
    ]


def check(case: AnswerCase, answer: Answer) -> list[str]:
    """Everything wrong with this answer (empty means it passed)."""
    problems = []
    text = answer.text.lower()
    if case.abstain != answer.abstained:
        problems.append("should have abstained" if case.abstain else "abstained but should not")
    if case.cites and case.cites not in {c.doc_id for c in answer.citations}:
        problems.append(f"does not cite {case.cites}")
    problems += [f"missing {word!r}" for word in case.includes if word.lower() not in text]
    problems += [f"contains {word!r}" for word in case.excludes if word.lower() in text]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-eval-answers")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--save", type=Path, help="write the answers and results as JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    embedder = build_embedder("local", settings)
    store = build_store(settings, embedder)
    if not store.exists():
        print("The index is empty. Run: uv run python -m tracevault.indexing.cli sync")
        return 2
    # Waiting out the per-minute token limit is fine here, unlike in the live app.
    llm = GroqLLM(
        settings.groq_api_key.get_secret_value(),
        settings.answer_model,
        max_retries=6,
        max_wait=90,
    )
    helper = GroqLLM(
        settings.groq_api_key.get_secret_value(),
        settings.helper_model,
        max_retries=6,
        max_wait=90,
    )
    assistant = Assistant(Retriever(store, embedder), llm, helper=helper)

    records, passed = [], 0
    cases = load_cases(args.golden)
    for case in cases:
        try:
            answer = assistant.ask(case.question, DEMO_USERS[case.user])
        except LLMError as exc:
            print(f"stopped at {case.id}: {exc}", file=sys.stderr)
            break
        problems = check(case, answer)
        passed += not problems
        print(f"{'PASS' if not problems else 'FAIL'} {case.id} {'; '.join(problems)}")
        if problems:
            print(f"     answer: {answer.text}")
        records.append(
            {
                **asdict(case),
                "answer": answer.text,
                "cited": [c.doc_id for c in answer.citations],
                "sources_seen": list(answer.sources_seen),
                "steps": [asdict(step) for step in answer.steps],
                "problems": problems,
            }
        )

    print(f"\n{passed} of {len(records)} passed ({len(cases)} cases, model {llm.model})")
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        summary = {"model": llm.model, "passed": passed, "run": len(records), "cases": records}
        args.save.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.save}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
