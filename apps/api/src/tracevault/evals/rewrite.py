"""Does rewording a casual question help the search? One small helper request per case.

    uv run python -m tracevault.evals.rewrite --save ../../evals/results/rewrite.json

Counts how often the right document is among those the answer model would be sent, with
the person's own words and with the reworded ones.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

from tracevault.core.settings import get_settings
from tracevault.indexing.cli import build_embedder, build_store
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.llm.client import GroqLLM, LLMError, Message
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.rag.answer import REWRITE_PROMPT, clean_query
from tracevault.retrieval.retriever import Retriever

DEFAULT_GOLDEN = DEFAULT_ROOT.parents[1] / "evals" / "rewrite_golden.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-eval-rewrite")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--save", type=Path, help="write the results as JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    settings = get_settings()
    if settings.groq_api_key is None:
        print("GROQ_API_KEY is missing from .env", file=sys.stderr)
        return 2
    embedder = build_embedder("local", settings)
    retriever = Retriever(build_store(settings, embedder), embedder)
    helper = GroqLLM(
        settings.groq_api_key.get_secret_value(),
        settings.helper_model,
        max_retries=4,
        max_wait=60,
    )
    golden = yaml.safe_load(args.golden.read_text(encoding="utf-8"))
    user = DEMO_USERS[golden["user"]]

    records = []
    for case in golden["cases"]:
        messages = [Message("system", REWRITE_PROMPT), Message("user", case["q"])]
        try:
            reply = helper.complete(messages, max_tokens=600).text
        except LLMError as exc:
            print(f"stopped at {case['id']}: {exc}", file=sys.stderr)
            break
        query = clean_query(reply, case["q"]) or case["q"]
        first, second = (
            case["expect"] in [s.doc_id for s in retriever.search(text, user)]
            for text in (case["q"], query)
        )
        records.append({**case, "reworded": query, "first": first, "second": second})
        print(f"{case['id']} {'ok ' if first else 'no '}-> {'ok ' if second else 'no '} {query}")

    totals = {
        "model": helper.model,
        "cases": len(records),
        "own_words": sum(r["first"] for r in records),
        "reworded": sum(r["second"] for r in records),
        "either": sum(r["first"] or r["second"] for r in records),
    }
    total = totals["cases"]
    print(f"\nright document found, out of {total}:")
    for name in ("own_words", "reworded", "either"):
        print(f"  {name:<10} {totals[name]}")
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        payload = {**totals, "results": records}
        args.save.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.save}")
    return 0 if len(records) == len(golden["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
