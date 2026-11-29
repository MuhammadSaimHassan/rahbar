#!/usr/bin/env python3
"""Agreement between the LLM faithfulness judge and hand labels (Part B end-to-end).

    python eval/judge_agreement.py eval/results/<run>-judge-sheet.jsonl

Hand labels live in eval/judge_labels.yaml, written by a group member after reading each
answer against its context (the context is in the judge sheet):

    labels:
      o01: {supported: true, by: Muhammad Hassan}
      o02: {supported: false, by: Saim Hassan, note: "says F grade, context says F/A"}

At least 8 labels are needed. Prints agreement, Cohen's kappa and the disagreements, and
writes <sheet>-agreement.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheet", type=Path)
    parser.add_argument("--labels", type=Path, default=HERE / "judge_labels.yaml")
    args = parser.parse_args()
    sheet = {row["id"]: row for row in map(json.loads, args.sheet.read_text(encoding="utf-8").splitlines())}
    labels = (yaml.safe_load(args.labels.read_text(encoding="utf-8")) or {}).get("labels") or {}
    pairs = [(qid, bool(sheet[qid]["judge_supported"]), bool(label["supported"]))
             for qid, label in labels.items() if qid in sheet and sheet[qid]["judge_supported"] is not None]
    if len(pairs) < 8:
        print(f"only {len(pairs)} labelled answers match this sheet; need at least 8")
    if not pairs:
        return 1
    agree = sum(j == h for _, j, h in pairs)
    n = len(pairs)
    p_judge = sum(j for _, j, _ in pairs) / n
    p_human = sum(h for _, _, h in pairs) / n
    expected = p_judge * p_human + (1 - p_judge) * (1 - p_human)
    kappa = (agree / n - expected) / (1 - expected) if expected < 1 else None
    result = {"sheet": args.sheet.name, "labelled": n, "agreement": round(agree / n, 4),
              "cohen_kappa": round(kappa, 4) if kappa is not None else None,
              "judge_supported_rate": round(p_judge, 4), "human_supported_rate": round(p_human, 4),
              "disagreements": [{"id": q, "judge": j, "human": h, "note": labels[q].get("note")}
                                for q, j, h in pairs if j != h]}
    print(f"judge vs hand labels: {agree}/{n} agree ({result['agreement']:.0%}), kappa {result['cohen_kappa']}")
    for d in result["disagreements"]:
        print(f"  {d['id']}: judge={d['judge']} human={d['human']} {d['note'] or ''}")
    out = args.sheet.with_name(args.sheet.stem + "-agreement.json")
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
