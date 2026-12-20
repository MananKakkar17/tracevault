"""Read the saved evaluation results so the Evaluations screen can show them.

Each result is a JSON file written by one of the evaluation commands. A missing or
unreadable file gives None rather than an error: the screen says "no saved result".
"""

import json
from pathlib import Path

from tracevault.ingestion.chunk_report import DEFAULT_ROOT

RESULTS = DEFAULT_ROOT.parents[1] / "evals" / "results"


def _load(path: Path | None) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None


def _newest(folder: Path, pattern: str, exclude: str = "") -> Path | None:
    found = [p for p in folder.glob(pattern) if not exclude or exclude not in p.name]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def _kinds(cases: list[dict]) -> list[dict]:
    by_kind: dict[str, list[dict]] = {}
    for case in cases:
        if case.get("recall_at_5") is not None:
            by_kind.setdefault(case["kind"], []).append(case)
    return [
        {
            "kind": kind,
            "questions": len(rows),
            "recall_at_5": sum(r["recall_at_5"] for r in rows) / len(rows),
            "mrr": sum(r["reciprocal_rank"] for r in rows) / len(rows),
        }
        for kind, rows in by_kind.items()
    ]


def _search(folder: Path) -> dict | None:
    before = _load(folder / "retrieval-baseline.json")
    now = _load(_newest(folder, "retrieval-*.json", exclude="baseline"))
    if not now and not before:
        return None
    mine = (now or before or {}).get("combined") or (now or before or {}).get("meaning") or {}
    return {
        "before": ((before or {}).get("meaning") or {}).get("totals") if now else None,
        "now": mine.get("totals"),
        "kinds": _kinds(mine.get("cases", [])),
        "meaning_only": ((now or {}).get("meaning") or {}).get("totals") if now else None,
        "keywords_only": ((now or {}).get("keywords") or {}).get("totals"),
    }


def _guard(folder: Path) -> dict | None:
    data = _load(folder / "guard-comparison.json")
    if not data:
        return None
    attacks, benign = data["attacks"], data["benign"]
    return {
        "attacks": len(attacks),
        "rules": sum(bool(a["rule"]) for a in attacks),
        "classifier": sum(a["score"] >= 0.5 for a in attacks),
        "either": sum(bool(a["rule"]) or a["score"] >= 0.5 for a in attacks),
        "ordinary": len(benign),
        "classifier_false_alarms": sum(b["score"] >= 0.5 for b in benign),
        "rule_false_alarms": sum(bool(b["rule"]) for b in benign),
    }


def read_results(folder: Path = RESULTS) -> dict:
    answers = _load(_newest(folder, "answers-*.json"))
    rewrite = _load(folder / "rewrite.json")
    attacks = _load(folder / "attacks.json")
    research = _load(folder / "research.json")
    return {
        "search": _search(folder),
        "answers": answers
        and {
            "model": answers["model"],
            "passed": answers["passed"],
            "run": answers["run"],
            "failed": [c["id"] for c in answers["cases"] if c["problems"]],
        },
        "rewording": rewrite
        and {k: rewrite[k] for k in ("cases", "own_words", "reworded", "either")},
        "attacks": attacks
        and {
            k: attacks[k]
            for k in (
                "run",
                "blocked_by_rules",
                "not_found",
                "answered_from_allowed_documents",
                "leaks",
            )
        },
        "research": research
        and {k: research[k] for k in ("cases", "quick_passed", "research_passed")},
        "guard": _guard(folder),
    }
