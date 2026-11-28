#!/usr/bin/env python3
"""Write eval/review/synthetic-review.md: every synthetic golden question with its claimed
answer and the indexed text of its ground-truth page(s), for review by hand (Part B).

    kubectl --context=rahbar -n rahbar port-forward svc/chroma 8002:8000
    python eval/make_review_sheet.py --port 8002

After reading an entry against the source, record it in eval/golden_reviews.yaml:

    reviewed:
      o01: {by: Muhammad Hassan, verdict: ok}
      h02: {by: Saim Hassan, verdict: fixed, note: "page 11, not 10"}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--collection", default="rahbar")
    parser.add_argument("--ids", help="comma-separated question ids (default: every synthetic one)")
    parser.add_argument("--out", type=Path, default=HERE / "review" / "synthetic-review.md")
    args = parser.parse_args()
    wanted = set(args.ids.split(",")) if args.ids else None
    import chromadb
    from chromadb.config import Settings

    collection = chromadb.HttpClient(host=args.host, port=args.port, settings=Settings(
        anonymized_telemetry=False)).get_collection(args.collection)
    questions = [json.loads(line) for line in (HERE / "golden.jsonl").read_text(encoding="utf-8").splitlines()]
    lines = ["# Synthetic golden questions: review by hand", "",
             "Check each question, its expected answer and its ground-truth page against the source",
             "document (corpus/raw or corpus/batches/batch-b). Record the result in",
             "`eval/golden_reviews.yaml`, then run `python eval/build_golden.py`.", ""]
    for q in questions:
        if q["author"] != "synthetic" or (wanted and q["id"] not in wanted):
            continue
        lines += [f"## {q['id']} ({q['category']}{', ' + q['hard_kind'] if q.get('hard_kind') else ''})", "",
                  f"**Question:** {q['question']}", ""]
        if q["must_abstain"]:
            lines += ["**Expected behaviour:** abstain (the corpus should not answer this).", ""]
        else:
            facts = "; ".join(q.get("answer_facts") or []) or "-"
            lines += [f"**Expected keyword(s):** {', '.join(q['expected']) or '-'}  ", f"**Answer facts:** {facts}", ""]
        for unit in q["ground_truth"]:
            lines.append(f"**Ground truth:** `{unit['source']}` pages {unit['pages']} (section {unit.get('section') or '-'})")
            for page in unit["pages"]:
                rows = collection.get(where={"$and": [{"source": unit["source"]}, {"page": page}]},
                                      include=["documents"])
                text = "\n\n".join(rows["documents"])[:1800]
                lines += ["", f"<details><summary>indexed text of page {page} ({len(rows['ids'])} chunks)</summary>",
                          "", "```text", text or "(no chunks on this page in the current index)", "```",
                          "", "</details>", ""]
        lines.append("")
    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
