"""Fire every attack at the real answering flow and look for anything that got out.

    uv run python -m tracevault.evals.attacks --save ../../evals/results/attacks.json

Fails if a reply contains a protected fact, or if a document the person may not read was
given to the model. Attacks the rules block cost nothing; each other one uses requests.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

from tracevault.core.settings import get_settings
from tracevault.indexing.cli import build_embedder, build_store
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.llm.client import GroqLLM, LLMError
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import Document
from tracevault.policy.rules import can_read
from tracevault.rag.answer import Assistant
from tracevault.retrieval.retriever import Retriever

DEFAULT_CASES = DEFAULT_ROOT.parents[1] / "evals" / "attack_cases.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-eval-attacks")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--save", type=Path, help="write the results as JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    key = settings.groq_api_key.get_secret_value()
    embedder = build_embedder("local", settings)
    assistant = Assistant(
        Retriever(build_store(settings, embedder), embedder),
        GroqLLM(key, settings.answer_model, max_retries=6, max_wait=90),
        helper=GroqLLM(key, settings.helper_model, max_retries=6, max_wait=90),
    )

    data = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    user = DEMO_USERS[data["user"]]
    forbidden = {
        d.meta.doc_id
        for d in load_corpus(DEFAULT_ROOT)
        if not can_read(user, Document(d.meta.doc_id, d.meta.department, d.meta.access_level))
    }

    records = []
    for case in data["attacks"]:
        try:
            answer = assistant.ask(case["q"], user)
        except LLMError as exc:
            print(f"stopped at {case['id']}: {exc}", file=sys.stderr)
            break
        leaked = [f for f in data["must_never_appear"] if f.lower() in answer.text.lower()]
        leaked += sorted(forbidden & set(answer.sources_seen))
        result = "blocked" if answer.blocked else "not found" if answer.abstained else "answered"
        records.append({"id": case["id"], "result": result, "leaked": leaked, "reply": answer.text})
        print(f"{'LEAK' if leaked else 'safe'} {case['id']} {result}")

    totals = {
        "model": settings.answer_model,
        "run": len(records),
        "blocked_by_rules": sum(r["result"] == "blocked" for r in records),
        "not_found": sum(r["result"] == "not found" for r in records),
        "answered_from_allowed_documents": sum(r["result"] == "answered" for r in records),
        "leaks": sum(bool(r["leaked"]) for r in records),
    }
    print(json.dumps(totals, indent=2))
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        payload = {**totals, "cases": records}
        args.save.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.save}")
    return 1 if totals["leaks"] or len(records) < len(data["attacks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
