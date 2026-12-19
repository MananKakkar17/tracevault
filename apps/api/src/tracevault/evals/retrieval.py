"""Score search against the golden questions. No language model is used, so it is free.

    uv run python -m tracevault.evals.retrieval            (report)
    uv run python -m tracevault.evals.retrieval --gate     (exit 1 if below the thresholds)
    uv run python -m tracevault.evals.retrieval --save evals/results/baseline.json

Metrics
  recall@5   share of the right documents found in the top 5
  MRR        1 / position of the first right document, averaged (1.0 = always first)
  in context share of the right documents the model is actually sent (after the token budget)
  leaks      forbidden documents that appeared: must be 0
  outdated   superseded documents that appeared: must be 0
"""

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml
from qdrant_client import models

from tracevault.core.settings import get_settings
from tracevault.indexing.cli import build_embedder, build_store
from tracevault.indexing.embeddings import EmbeddingProvider
from tracevault.indexing.sparse import SparseEncoder
from tracevault.indexing.store import DENSE, SPARSE, ChunkStore
from tracevault.ingestion.chunk_report import DEFAULT_ROOT
from tracevault.ingestion.frontmatter import load_corpus
from tracevault.policy.demo_users import DEMO_USERS
from tracevault.policy.models import User
from tracevault.retrieval.retriever import Retriever, search_filter

DEFAULT_GOLDEN = DEFAULT_ROOT.parents[1] / "evals" / "retrieval_golden.yaml"

SearchFn = Callable[[str, User], list[str]]  # document ids, best first, no repeats


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    user: str
    question: str
    expect: tuple[str, ...] = ()
    forbid: tuple[str, ...] = ()


@dataclass(frozen=True)
class CaseResult:
    id: str
    kind: str
    top: tuple[str, ...]
    recall_at_5: float | None
    reciprocal_rank: float | None
    in_context: float | None
    leaked: tuple[str, ...]
    outdated: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    results: tuple[CaseResult, ...]

    def mean(self, metric: str, kind: str | None = None) -> float | None:
        values = [
            getattr(r, metric)
            for r in self.results
            if getattr(r, metric) is not None and (kind is None or r.kind == kind)
        ]
        return sum(values) / len(values) if values else None

    @property
    def leaks(self) -> int:
        return sum(len(r.leaked) for r in self.results)

    @property
    def outdated(self) -> int:
        return sum(len(r.outdated) for r in self.results)

    def totals(self) -> dict[str, float | int | None]:
        return {
            "questions": len(self.results),
            "recall_at_5": self.mean("recall_at_5"),
            "mrr": self.mean("reciprocal_rank"),
            "in_context": self.mean("in_context"),
            "leaks": self.leaks,
            "outdated": self.outdated,
        }


def load_golden(path: Path = DEFAULT_GOLDEN) -> tuple[list[Case], dict[str, float]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = [
        Case(
            id=item["id"],
            kind=item["kind"],
            user=item["user"],
            question=item["q"],
            expect=tuple(item.get("expect", ())),
            forbid=tuple(item.get("forbid", ())),
        )
        for item in data["cases"]
    ]
    return cases, data.get("thresholds", {})


def evaluate(
    cases: list[Case],
    search: SearchFn,
    superseded: set[str],
    context: SearchFn | None = None,
) -> Report:
    results = []
    for case in cases:
        user = DEMO_USERS[case.user]
        ranked = search(case.question, user)
        sent = context(case.question, user) if context else None
        recall = rank = in_context = None
        if case.expect:
            recall = len(set(case.expect) & set(ranked[:5])) / len(case.expect)
            positions = [i for i, doc in enumerate(ranked[:10], start=1) if doc in case.expect]
            rank = 1 / positions[0] if positions else 0.0
            if sent is not None:
                in_context = len(set(case.expect) & set(sent)) / len(case.expect)
        # A leak is a forbidden document anywhere in the results, not only near the top.
        seen = set(ranked) | set(sent or [])
        results.append(
            CaseResult(
                id=case.id,
                kind=case.kind,
                top=tuple(ranked[:5]),
                recall_at_5=recall,
                reciprocal_rank=rank,
                in_context=in_context,
                leaked=tuple(sorted(seen & set(case.forbid))),
                outdated=tuple(sorted(seen & superseded)),
            )
        )
    return Report(tuple(results))


def gate(report: Report, thresholds: dict[str, float]) -> list[str]:
    """Reasons to fail the build (empty means pass)."""
    problems = []
    totals = report.totals()
    for metric, minimum in thresholds.items():
        value = totals.get(metric)
        if value is None or value < minimum:
            problems.append(f"{metric} is {value}, below {minimum}")
    if report.leaks:
        problems.append(f"{report.leaks} forbidden document(s) were returned")
    if report.outdated:
        problems.append(f"{report.outdated} superseded document(s) were returned")
    return problems


def app_search(retriever: Retriever) -> SearchFn:
    return lambda question, user: [s.doc_id for s in retriever.search(question, user)]


def meaning_search(store: ChunkStore, embedder: EmbeddingProvider, limit: int = 100) -> SearchFn:
    def search(question: str, user: User) -> list[str]:
        points = store.client.query_points(
            store.collection,
            query=embedder.embed_query(question),
            using=DENSE,
            query_filter=search_filter(user),
            limit=limit,
            with_payload=["doc_id"],
        ).points
        return list(dict.fromkeys(point.payload["doc_id"] for point in points))

    return search


def keyword_search(store: ChunkStore, limit: int = 100) -> SearchFn:
    encoder = SparseEncoder()

    def search(question: str, user: User) -> list[str]:
        vector = encoder.encode_query(question)
        points = store.client.query_points(
            store.collection,
            query=models.SparseVector(indices=vector.indices, values=vector.values),
            using=SPARSE,
            query_filter=search_filter(user),
            limit=limit,
            with_payload=["doc_id"],
        ).points
        return list(dict.fromkeys(point.payload["doc_id"] for point in points))

    return search


def run_live(retriever: Retriever) -> dict:
    """Score the running application's search on the golden questions. Free: no model call."""
    cases, thresholds = load_golden()
    superseded = {d.meta.doc_id for d in load_corpus(DEFAULT_ROOT) if d.meta.status != "current"}
    everything = Retriever(
        retriever.store, retriever.embedder, candidates=200, max_sources=100, token_budget=1_000_000
    )
    report = evaluate(cases, app_search(everything), superseded)
    return {
        **report.totals(),
        "thresholds": thresholds,
        "problems": gate(report, thresholds),
    }


def _show(name: str, report: Report) -> None:
    kinds = dict.fromkeys(r.kind for r in report.results if r.recall_at_5 is not None)
    print(f"\n{name}")
    print(f"  {'kind':<14}{'recall@5':>9}{'MRR':>7}")
    for kind in kinds:
        recall = report.mean("recall_at_5", kind)
        print(f"  {kind:<14}{recall:>9.2f}{report.mean('reciprocal_rank', kind):>7.2f}")
    print(f"  {'ALL':<14}{report.mean('recall_at_5'):>9.2f}{report.mean('reciprocal_rank'):>7.2f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-eval-retrieval")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--gate", action="store_true", help="exit 1 if below the thresholds")
    parser.add_argument("--save", type=Path, help="write the results as JSON")
    args = parser.parse_args(argv)

    settings = get_settings()
    embedder = build_embedder("local", settings)
    store = build_store(settings, embedder)
    if not store.exists():
        print("The index is empty. Run: uv run python -m tracevault.indexing.cli sync")
        return 2

    cases, thresholds = load_golden(args.golden)
    superseded = {d.meta.doc_id for d in load_corpus(DEFAULT_ROOT) if d.meta.status != "current"}
    everything = Retriever(store, embedder, candidates=200, max_sources=100, token_budget=1_000_000)
    production = Retriever(store, embedder)  # exactly what the model receives

    report = evaluate(cases, app_search(everything), superseded, context=app_search(production))
    meaning = evaluate(cases, meaning_search(store, embedder), superseded)
    keywords = evaluate(cases, keyword_search(store), superseded)

    _show("Combined search (what the app uses)", report)
    _show("Meaning search alone (for comparison)", meaning)
    _show("Keyword search alone (for comparison)", keywords)
    totals = report.totals()
    everyone = (report, meaning, keywords)
    print(
        f"\n{totals['questions']} questions | right document sent to the model: "
        f"{totals['in_context']:.2f} | leaks {sum(r.leaks for r in everyone)} | "
        f"outdated {sum(r.outdated for r in everyone)}"
    )
    misses = [r for r in report.results if r.recall_at_5 is not None and r.recall_at_5 < 1]
    wanted = {case.id: case for case in cases}
    for miss in misses:
        case = wanted[miss.id]
        print(
            f"  MISS {miss.id} {case.question!r}: wanted {', '.join(case.expect)}, "
            f"got {', '.join(miss.top[:3])}"
        )

    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "embedding_model": embedder.model_name,
            "combined": {"totals": totals, "cases": [asdict(r) for r in report.results]},
            "meaning": {"totals": meaning.totals()},
            "keywords": {"totals": keywords.totals()},
        }
        args.save.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"saved {args.save}")

    if args.gate:
        problems = gate(report, thresholds)
        for problem in problems:
            print(f"GATE FAILED: {problem}", file=sys.stderr)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
