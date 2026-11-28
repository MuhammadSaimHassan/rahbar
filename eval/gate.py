#!/usr/bin/env python3
"""Release gate (Assignment 3, Part C2; paper 4.2.6): candidate suite result vs baseline.

    python eval/gate.py eval/results/<candidate>.json --baseline eval/results/<baseline>.json
                        [--thresholds eval/gate.yaml]

Exit 0 = PASS (the candidate may be rolled out), 1 = FAIL, 2 = cannot compare (different
golden set, missing metric). Writes <candidate>-gate.json and prints the decision table.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def value(result: dict, path: str):
    node = result
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, (int, float)) and not isinstance(node, bool) else None


def evaluate(candidate: dict, baseline: dict | None, rules: list[dict]) -> list[dict]:
    rows = []
    for rule in rules:
        metric = rule["metric"]
        have = value(candidate, metric)
        base = value(baseline, metric) if baseline else None
        if "max_drop_vs_baseline" in rule:
            limit = None if base is None else round(base - rule["max_drop_vs_baseline"], 4)
            text, ok = f">= baseline - {rule['max_drop_vs_baseline']}", lambda h, lim: h >= lim - 1e-9
        elif "min_vs_baseline" in rule:
            limit = None if base is None else round(base + rule["min_vs_baseline"], 4)
            text, ok = f">= baseline + {rule['min_vs_baseline']}", lambda h, lim: h >= lim - 1e-9
        elif "min" in rule:
            limit, text, ok = rule["min"], f">= {rule['min']}", lambda h, lim: h >= lim - 1e-9
        else:
            limit, text, ok = rule["max"], f"<= {rule['max']}", lambda h, lim: h <= lim + 1e-9
        if have is None or limit is None:
            verdict = "MISSING"
        else:
            verdict = "PASS" if ok(have, limit) else "FAIL"
        rows.append({"metric": metric, "rule": text, "baseline": base, "candidate": have,
                     "limit": limit, "verdict": verdict})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, default=HERE / "gate.yaml")
    args = parser.parse_args()
    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    rules = yaml.safe_load(args.thresholds.read_text(encoding="utf-8"))["rules"]
    if (candidate["golden"]["sha256"] != baseline["golden"]["sha256"]
            or candidate["golden"].get("ids") != baseline["golden"].get("ids")):
        print("GATE CANNOT COMPARE: candidate and baseline used different golden questions")
        return 2
    rows = evaluate(candidate, baseline, rules)
    failed = [r for r in rows if r["verdict"] != "PASS"]
    decision = "PASS" if not failed else "FAIL"
    print(f"Release gate: candidate {candidate['run_id']} ({candidate['label']}, index "
          f"{candidate['index'].get('collection')}) vs baseline {baseline['run_id']} "
          f"({baseline['label']}, index {baseline['index'].get('collection')})")
    print(f"thresholds: {args.thresholds}\n")
    print(f"{'metric':<42} {'rule':<26} {'baseline':>9} {'candidate':>10} {'limit':>9}  verdict")
    for r in rows:
        fmt = lambda v: "-" if v is None else f"{v:.4g}"  # noqa: E731
        print(f"{r['metric']:<42} {r['rule']:<26} {fmt(r['baseline']):>9} {fmt(r['candidate']):>10} "
              f"{fmt(r['limit']):>9}  {r['verdict']}")
    print(f"\nGATE {decision}" + (f": {', '.join(r['metric'].split('.')[-1] for r in failed)}" if failed else ""))
    out = args.candidate.with_name(args.candidate.stem + "-gate.json")
    out.write_text(json.dumps({"decision": decision, "candidate": candidate["run_id"],
                               "baseline": baseline["run_id"], "thresholds": rules, "rules": rows},
                              indent=2) + "\n", encoding="utf-8")
    if any(r["verdict"] == "MISSING" for r in rows):
        return 2 if not [r for r in rows if r["verdict"] == "FAIL"] else 1
    return 0 if decision == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
