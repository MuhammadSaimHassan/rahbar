#!/usr/bin/env python3
"""Query coverage: do the tests still match real usage? (Assignment 3, Part E2/E4; paper 4.2.7)

    python eval/coverage.py [--threshold 0.70] [--min-share 0.85] [--label before]

For every live query, find the most similar golden question (cosine of nomic-embed-text
query embeddings). A live query is covered when that score reaches --threshold. The
share of covered queries must reach --min-share (the paper flags a gap when fewer than
85% reach the score); otherwise the script exits 1. Uncovered queries are grouped into
topics by similarity to each other.

Threshold 0.70 is measured, not guessed: on eval/embedding_pairs.jsonl every paraphrase
pair scores >= 0.725 and every same-domain pair with a different meaning scores <= 0.579
(see the module level of any suite result), so 0.70 counts rewordings of a tested
question as covered and different questions as not covered.

Writes eval/results/coverage-<UTC time>-<label>.{json,md}.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
STOP = set("""a an and are as at be by can do does for from get how i if in is it my of on or
the to what when where which who will with you your me there this that any much many""".split())


def embed(client: httpx.Client, model: str, texts: list[str]) -> list[list[float]]:
    prefix = "search_query: " if model.split(":")[0] == "nomic-embed-text" else ""
    vectors = []
    for offset in range(0, len(texts), 16):
        reply = client.post("/api/embed", json={"model": model, "truncate": False,
                                                "input": [prefix + t for t in texts[offset:offset + 16]]})
        reply.raise_for_status()
        vectors += reply.json()["embeddings"]
    return vectors


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))


def group(items: list[dict], vectors: dict[str, list[float]], link: float) -> list[dict]:
    """Greedy single-link grouping of uncovered queries; each group named by its common words."""
    groups: list[list[dict]] = []
    for item in items:
        for members in groups:
            if max(cosine(vectors[item["id"]], vectors[m["id"]]) for m in members) >= link:
                members.append(item)
                break
        else:
            groups.append([item])
    named = []
    for members in groups:
        words = Counter(w for m in members for w in set(re.findall(r"[a-z]+", m["query"].lower()))
                        if w not in STOP and len(w) > 2)
        topic = " / ".join(w for w, _ in words.most_common(3)) or members[0]["query"]
        named.append({"topic": topic, "queries": [m["query"] for m in members],
                      "ids": [m["id"] for m in members]})
    return sorted(named, key=lambda g: -len(g["queries"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--golden", type=Path, default=HERE / "golden.jsonl")
    parser.add_argument("--live", type=Path, default=HERE / "live_queries.jsonl")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--model", default="nomic-embed-text")
    parser.add_argument("--threshold", type=float, default=0.70)
    parser.add_argument("--min-share", type=float, default=0.85)
    parser.add_argument("--group-link", type=float, default=0.62,
                        help="uncovered queries at least this similar share a topic")
    parser.add_argument("--label", default="run")
    parser.add_argument("--out-dir", type=Path, default=HERE / "results")
    args = parser.parse_args()
    golden = [json.loads(line) for line in args.golden.read_text(encoding="utf-8").splitlines() if line.strip()]
    live = [json.loads(line) for line in args.live.read_text(encoding="utf-8").splitlines() if line.strip()]
    client = httpx.Client(base_url=args.ollama, timeout=120, trust_env=False)
    golden_vectors = embed(client, args.model, [q["question"] for q in golden])
    live_vectors = embed(client, args.model, [q["query"] for q in live])
    rows = []
    for query, vector in zip(live, live_vectors):
        scores = [cosine(vector, g) for g in golden_vectors]
        best = max(range(len(scores)), key=scores.__getitem__)
        rows.append({"id": query["id"], "query": query["query"], "intent": query.get("intent"),
                     "best_golden": golden[best]["id"], "best_question": golden[best]["question"],
                     "score": round(scores[best], 4), "covered": scores[best] >= args.threshold})
    covered = sum(r["covered"] for r in rows)
    share = covered / len(rows)
    uncovered = [r for r in rows if not r["covered"]]
    topics = group(uncovered, {q["id"]: v for q, v in zip(live, live_vectors)}, args.group_link)
    by_intent = {intent: {"queries": len(sub := [r for r in rows if r["intent"] == intent]),
                          "covered": sum(r["covered"] for r in sub)}
                 for intent in sorted({r["intent"] for r in rows if r["intent"]})}
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    result = {"run_id": run, "label": args.label, "golden_questions": len(golden),
              "live_queries": len(rows), "threshold": args.threshold, "min_share": args.min_share,
              "covered": covered, "coverage_share": round(share, 4),
              "passed": share >= args.min_share, "by_intent": by_intent,
              "uncovered_topics": topics, "per_query": rows}
    lines = [f"# Query coverage {run} ({args.label})", "",
             f"{len(rows)} live queries vs {len(golden)} golden questions; threshold {args.threshold}; "
             f"required share {args.min_share:.0%}", "",
             f"**Covered: {covered}/{len(rows)} = {share:.1%} -> {'PASS' if result['passed'] else 'GAP (below required share)'}**",
             "", f"By intent: {json.dumps(by_intent)}", "",
             "## Uncovered queries grouped into topics", ""]
    for t in topics:
        lines.append(f"- **{t['topic']}** ({len(t['queries'])}): " + "; ".join(f"\"{q}\"" for q in t["queries"]))
    lines += ["", "## Every live query", "", "| id | query | best golden | score | covered |",
              "| --- | --- | --- | --- | --- |"]
    lines += [f"| {r['id']} | {r['query']} | {r['best_golden']} | {r['score']} | {'yes' if r['covered'] else '**no**'} |"
              for r in rows]
    text = "\n".join(lines) + "\n"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.out_dir / f"coverage-{run}-{args.label}"
    stem.with_suffix(".json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    stem.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    print(f"written {stem.with_suffix('.json')}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
