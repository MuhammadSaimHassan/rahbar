#!/usr/bin/env python3
"""Compare two suite result files metric by metric (Part B stochasticity, Part C1, Part E3).

    python eval/compare_runs.py eval/results/<run1>.json eval/results/<run2>.json [--out f.md]

Prints every module, component and end-to-end metric for both runs and the difference,
then lists the questions whose outcome, answer text or retrieved documents differ.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

METRICS = [
    ("module", "paraphrase_mean_cosine"), ("module", "unrelated_mean_cosine"), ("module", "gap"),
    ("module", "in_domain_gap"), ("module", "embed_ms_per_chunk.mean"),
    ("module", "determinism.max_abs_component_difference"),
    ("component", "summary.recall@3"), ("component", "summary.recall@5"),
    ("component", "summary.mrr"), ("component", "summary.ndcg@5"),
    ("noise", "recall@5"), ("noise", "ndcg@5"),
    ("end_to_end", "summary.faithfulness"), ("end_to_end", "summary.abstention_correctness"),
    ("end_to_end", "summary.citation_validity"), ("end_to_end", "summary.answered_rate"),
    ("end_to_end", "summary.keyword_correctness"), ("end_to_end", "summary.fallback_rate"),
    ("end_to_end", "summary.latency_s.p50"), ("end_to_end", "summary.latency_s.p95"),
]


def get(result: dict, section: str, path: str):
    value = result.get(section)
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def restrict(result: dict, ids: set[str]) -> dict:
    """Recompute the component and end-to-end summaries over a subset of questions, so two
    runs over different question sets can be compared on the questions they share."""
    from statistics import mean

    def avg(values):
        values = [v for v in values if v is not None]
        return round(mean(values), 4) if values else None

    def pct(values, q):
        if not values:
            return None
        values = sorted(values)
        pos = (len(values) - 1) * q
        lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
        return round(values[lo] + (values[hi] - values[lo]) * (pos - lo), 4)

    out = json.loads(json.dumps(result))
    rows = [r for r in result["component"]["per_question"] if r["id"] in ids and "recall@5" in r]
    out["component"]["per_question"] = [r for r in result["component"]["per_question"] if r["id"] in ids]
    for metric in ("recall@3", "recall@5", "mrr", "ndcg@5"):
        out["component"]["summary"][metric] = avg([r[metric] for r in rows])
    noisy = [r for r in result["noise"]["per_question"] if r["id"] in ids]
    for metric in ("recall@3", "recall@5", "mrr", "ndcg@5"):
        out["noise"][metric] = avg([r[metric] for r in noisy])
    if result.get("end_to_end"):
        e2e = [r for r in result["end_to_end"]["per_question"] if r["id"] in ids]
        answerable = [r for r in e2e if "keyword_correct" in r]
        judged = [r for r in e2e if r.get("judge", {}).get("supported") is not None]
        cites = sum(len(r["citations"]) for r in e2e)
        seconds = [r["seconds"] for r in e2e]
        out["end_to_end"]["per_question"] = e2e
        out["end_to_end"]["summary"].update({
            "faithfulness": avg([1.0 if r["judge"]["supported"] else 0.0 for r in judged]),
            "abstention_correctness": avg([1.0 if r["abstention_correct"] else 0.0
                                           for r in e2e if "abstention_correct" in r]),
            "citation_validity": round(sum(r["valid_citations"] for r in e2e) / cites, 4) if cites else None,
            "answered_rate": avg([1.0 if r["answered"] else 0.0 for r in answerable]),
            "keyword_correctness": avg([1.0 if r["keyword_correct"] else 0.0 for r in answerable]),
            "fallback_rate": avg([1.0 if r["outcome"] == "fallback" else 0.0 for r in e2e]),
            "latency_s": {"p50": pct(seconds, .5), "p95": pct(seconds, .95)},
        })
    out["golden"] = {**result["golden"], "questions": len(ids), "ids": sorted(ids)}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--shared-only", action="store_true",
                        help="compare only the questions both runs answered (subset runs)")
    args = parser.parse_args()
    a = json.loads(args.first.read_text(encoding="utf-8"))
    b = json.loads(args.second.read_text(encoding="utf-8"))
    if args.shared_only:
        shared = set(a["golden"]["ids"]) & set(b["golden"]["ids"])
        a, b = restrict(a, shared), restrict(b, shared)
    lines = [f"# {a['run_id']} ({a['label']}) vs {b['run_id']} ({b['label']})", "",
             f"Index: {a['index']} -> {b['index']}",
             f"Golden: {a['golden']['questions']} q ({a['golden']['sha256'][:12]}) -> "
             f"{b['golden']['questions']} q ({b['golden']['sha256'][:12]})", "",
             "| Level | Metric | first | second | difference |", "| --- | --- | --- | --- | --- |"]
    for section, path in METRICS:
        x, y = get(a, section, path), get(b, section, path)
        diff = round(y - x, 4) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else "-"
        lines.append(f"| {section} | {path.replace('summary.', '')} | {x} | {y} | {diff} |")
    changed = []
    if a.get("end_to_end") and b.get("end_to_end"):
        second = {r["id"]: r for r in b["end_to_end"]["per_question"]}
        for row in a["end_to_end"]["per_question"]:
            other = second.get(row["id"])
            if other is None:
                continue
            what = []
            if row["outcome"] != other["outcome"]:
                what.append(f"outcome {row['outcome']} -> {other['outcome']}")
            elif row["answer"] != other["answer"]:
                what.append("answer text differs")
            if row.get("judge", {}).get("supported") != other.get("judge", {}).get("supported"):
                what.append(f"judge {row.get('judge', {}).get('supported')} -> {other.get('judge', {}).get('supported')}")
            if what:
                changed.append(f"- {row['id']}: {'; '.join(what)}")
    retrieval_changed = []
    second_rows = {r["id"]: r for r in b["component"]["per_question"]}
    for row in a["component"]["per_question"]:
        other = second_rows.get(row["id"])
        if other and [(h["source"], h["page"]) for h in row["retrieved"]] != \
                [(h["source"], h["page"]) for h in other["retrieved"]]:
            retrieval_changed.append(row["id"])
    lines += ["", f"Questions whose retrieved documents/pages differ: {', '.join(retrieval_changed) or 'none'}",
              "", "Questions whose answer differs:", *(changed or ["- none"]), ""]
    text = "\n".join(lines)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
