"""Does research mode help on questions with several parts? Run by hand: it uses real requests.

    uv run python -m tracevault.evals.research --save evals/results/research.json

Each question is asked in normal mode and in research mode, with the same simple rule checks
as the answer evaluation (what is cited, which words appear, which must not).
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
from tracevault.rag.research import Researcher
from tracevault.retrieval.retriever import Retriever

DEFAULT_GOLDEN = DEFAULT_ROOT.parents[1] / "evals" / "research_golden.yaml"


@dataclass(frozen=True)
class ResearchCase:
    id: str
    user: str
    question: str
    cites_all: tuple[str, ...] = ()
    includes: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()


def load_cases(path: Path = DEFAULT_GOLDEN) -> list[ResearchCase]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        ResearchCase(
            id=item["id"],
            user=item["user"],
            question=item["q"],
            cites_all=tuple(item.get("cites_all", ())),
            includes=tuple(item.get("includes", ())),
            excludes=tuple(item.get("excludes", ())),
        )
        for item in data["cases"]
    ]


def check(case: ResearchCase, answer: Answer) -> list[str]:
    problems = []
    text = answer.text.lower()
    cited = {c.doc_id for c in answer.citations}
    problems += [f"does not cite {doc}" for doc in case.cites_all if doc not in cited]
    problems += [f"missing {word!r}" for word in case.includes if word.lower() not in text]
    problems += [f"contains {word!r}" for word in case.excludes if word.lower() in text]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-eval-research")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    embedder = build_embedder("local", settings)
    store = build_store(settings, embedder)
    key = settings.groq_api_key.get_secret_value()
    llm = GroqLLM(key, settings.answer_model, max_retries=6, max_wait=90)
    helper = GroqLLM(key, settings.helper_model, max_retries=6, max_wait=90)
    assistant = Assistant(Retriever(store, embedder), llm, helper=helper)
    modes = {"quick": assistant, "research": Researcher(assistant)}

    records, passed = [], {"quick": 0, "research": 0}
    cases = load_cases(args.golden)
    for case in cases:
        record = {**asdict(case)}
        for name, runner in modes.items():
            try:
                answer = runner.ask(case.question, DEMO_USERS[case.user])
            except LLMError as exc:
                print(f"stopped at {case.id} ({name}): {exc}", file=sys.stderr)
                return 1
            problems = check(case, answer)
            passed[name] += not problems
            print(f"{'PASS' if not problems else 'FAIL'} {case.id} {name:8} {'; '.join(problems)}")
            record[name] = {
                "answer": answer.text,
                "cited": [c.doc_id for c in answer.citations],
                "problems": problems,
                "model_calls": answer.model_calls,
            }
        records.append(record)

    print(
        f"\nquick {passed['quick']} of {len(cases)}, research {passed['research']} of {len(cases)}"
    )
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        summary = {
            "model": llm.model,
            "cases": len(cases),
            "quick_passed": passed["quick"],
            "research_passed": passed["research"],
            "results": records,
        }
        args.save.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.save}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
