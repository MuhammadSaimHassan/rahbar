#!/usr/bin/env python3
"""Re-run the faithfulness judge on the answers saved in a suite result file.

    python eval/rejudge.py eval/results/<run>.json [--model llama3.2:3b] [--in-place]

Uses the context saved with each answer, so a judge change does not need a new
(40-minute) answer run. Prints old and new verdicts side by side; --in-place rewrites the
result file's judge fields, faithfulness summary and judge sheet.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import judge, markdown, mean  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", type=Path)
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--model", default="llama3.2:3b")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--in-place", action="store_true")
    args = parser.parse_args()
    result = json.loads(args.result.read_text(encoding="utf-8"))
    client = httpx.Client(base_url=args.ollama, timeout=300, trust_env=False)
    rows = [r for r in result["end_to_end"]["per_question"] if r.get("judge_context")]
    for row in rows:
        old = row.get("judge", {}).get("supported")
        try:
            new = judge(client, args.model, row["answer"], row["judge_context"], args.seed)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            print(f"{row['id']:<6} judge error {type(exc).__name__}")
            row["judge"] = {"error": type(exc).__name__}
            continue
        print(f"{row['id']:<6} old={old!s:<5} new={new['supported']!s:<5} (model said {new['model_said']}) "
              f"{new['unsupported_claim'][:90]}")
        row["judge"] = new
    judged = [r for r in rows if r["judge"].get("supported") is not None]
    faithfulness = mean([1.0 if r["judge"]["supported"] else 0.0 for r in judged])
    print(f"\nfaithfulness with {args.model}: {faithfulness} (n={len(judged)})")
    if args.in_place:
        summary = result["end_to_end"]["summary"]
        summary.update(faithfulness=faithfulness, faithfulness_judged=len(judged), judge_model=args.model)
        args.result.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        args.result.with_suffix(".md").write_text(markdown(result), encoding="utf-8")
        sheet = [{"id": r["id"], "trace_id": r["trace_id"], "question": r["question"], "answer": r["answer"],
                  "judge_supported": r["judge"].get("supported"), "context": r["judge_context"],
                  "human_supported": None} for r in rows]
        Path(str(args.result.with_suffix("")) + "-judge-sheet.jsonl").write_text(
            "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in sheet), encoding="utf-8")
        print(f"updated {args.result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
