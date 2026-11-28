#!/usr/bin/env python3
"""Trace tools (Assignment 3, Part D2 and D3).

    python scripts/trace.py pull                       # copy traces from the cluster into traces/
    python scripts/trace.py pull --from-logs           # or read them from kubectl logs
    python scripts/trace.py show <trace_id>            # exact context and prompt of one answer
    python scripts/trace.py summary --since 2h         # metrics over a time window
    python scripts/trace.py summary --from 2026-11-28T10:00 --to 2026-11-28T12:00 --out f.json
    python scripts/trace.py list --since 1h            # one line per trace

`show` rebuilds the answer's evidence and prompt from the trace alone (the stored
messages, checked against the stored sha256), so it is still exact after the index
has changed or the chunks have been deleted.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import statistics
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TRACES = ROOT / "traces"


# -- loading -------------------------------------------------------------------------
def load(folder: Path) -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for file in sorted(folder.glob("*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                records[record["trace_id"] + record["timestamp"]] = record
    return sorted(records.values(), key=lambda r: r["timestamp"])


def window(records: list[dict], since: str | None, start: str | None, end: str | None) -> list[dict]:
    def parse(value: str) -> datetime:
        moment = datetime.fromisoformat(value)
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)

    low = high = None
    if since:
        amount, unit = int(since[:-1]), since[-1]
        low = datetime.now(timezone.utc) - timedelta(**{{"m": "minutes", "h": "hours",
                                                        "d": "days"}[unit]: amount})
    if start:
        low = parse(start)
    if end:
        high = parse(end)
    return [r for r in records if (low is None or parse(r["timestamp"]) >= low)
            and (high is None or parse(r["timestamp"]) <= high)]


def kubectl(args: list[str], context: str, namespace: str) -> bytes:
    result = subprocess.run(["kubectl", f"--context={context}", "-n", namespace, *args],
                            capture_output=True)
    if result.returncode != 0:
        raise SystemExit(result.stderr.decode(errors="replace").strip())
    return result.stdout


# -- commands ------------------------------------------------------------------------
def pull(args: argparse.Namespace) -> int:
    args.dir.mkdir(parents=True, exist_ok=True)
    if args.from_logs:
        pods = kubectl(["get", "pods", "-l", "app=api", "-o", "jsonpath={.items[*].metadata.name}"],
                       args.context, args.namespace).decode().split()
        count = 0
        for pod in pods:
            lines = []
            for line in kubectl(["logs", pod, "--tail=-1"], args.context, args.namespace).decode(
                    "utf-8", errors="replace").splitlines():
                if '"logger": "rahbar.trace"' in line:
                    lines.append(json.dumps(json.loads(line)["trace"], ensure_ascii=False))
            (args.dir / f"from-logs-{pod}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            count += len(lines)
        print(f"{count} trace records from kubectl logs of {len(pods)} API pods into {args.dir}")
        return 0
    pod = kubectl(["get", "pod", "-l", "app=lake-browser", "-o", "jsonpath={.items[0].metadata.name}"],
                  args.context, args.namespace).decode().strip()
    archive = kubectl(["exec", pod, "--", "tar", "-cf", "-", "-C", "/data/traces", "."],
                      args.context, args.namespace)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(args.dir, filter="data")
    print(f"{len(load(args.dir))} trace records in {args.dir} (from the traces volume)")
    return 0


def show(args: argparse.Namespace) -> int:
    matches = [r for r in load(args.dir) if r["trace_id"].startswith(args.trace_id)]
    if not matches:
        print(f"no trace {args.trace_id} in {args.dir}", file=sys.stderr)
        return 1
    r = matches[-1]
    prompt = r.get("prompt")
    print(f"trace      {r['trace_id']}   {r['timestamp']}   pod {r.get('pod')}")
    print(f"query      {r['query']}")
    if r.get("rewritten_query"):
        print(f"rewritten  {r['rewritten_query']!r}")
    index, emb = r["index"], r["embedding"]
    print(f"index      collection={index['collection']} generation={index['generation']} "
          f"mode={index.get('mode')}")
    print(f"embedding  {emb['model']} version={emb['version']} dim={emb['dimension']}")
    ret = r["retrieval"]
    print(f"retrieval  top_k={ret['top_k']} filters={json.dumps(ret['filters'])} "
          f"relevance_floor={ret['relevance_floor']} reranker={r.get('reranker') or 'none'}")
    print("\n rank  score   doc_key                                    status    page  section / chunk")
    for hit in ret["results"]:
        used = "*" if hit["chunk_id"] in r.get("reranked_order", []) else " "
        print(f" {used}{hit['rank']:<3}  {hit['score']:.4f}  {str(hit.get('doc_key')):<42} "
              f"{str(hit.get('status')):<9} {str(hit.get('page')):<5} {hit['section'][:40]} / {hit['chunk_id'][:12]}")
    print(" (* = passed guardrails and relevance floor, in prompt order)")
    for action in r["guardrails"] or [{"rail": "-", "action": "none"}]:
        print(f"guardrail  {json.dumps(action)}")
    model = r["model"]
    print(f"model      {model['provider']} {model['name']} version={model['version']} "
          f"params={json.dumps(model['parameters'])}")
    if prompt is None:
        print("\nno prompt: the model was not called (abstained before generation or retrieval failed)")
    else:
        digest = hashlib.sha256(json.dumps(prompt["messages"], ensure_ascii=False, sort_keys=True)
                                .encode("utf-8")).hexdigest()
        print(f"prompt     sha256={prompt['sha256']} ({'verified' if digest == prompt['sha256'] else 'MISMATCH'})")
        for message in prompt["messages"]:
            print(f"\n===== {message['role'].upper()} MESSAGE =====")
            content = message["content"]
            try:
                payload = json.loads(content)
            except json.JSONDecodeError:
                print(content)
                continue
            for item in payload.get("evidence", []):
                print(f"--- evidence {item['number']}: {item['source']} p{item.get('page')} / {item['section']}")
                print(item["text"])
            print(f"--- question: {payload.get('question')}")
    print("\n===== RESPONSE =====")
    print(f"outcome={r['outcome']} cache={r['cache']} attempts={r['generation']['attempts']}")
    for error in r["generation"]["errors"]:
        print(f"error      {json.dumps(error)}")
    print(r["response"]["answer"])
    for citation in r["response"]["citations"]:
        print(f"  cites {citation['source']} p{citation.get('page')} / {citation['section']}")
    print(f"latency_ms {json.dumps(r['latency_ms'])}")
    return 0


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = int(position), min(int(position) + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 4)


def summarise(records: list[dict]) -> dict[str, Any]:
    top1 = [r["retrieval"]["results"][0]["score"] for r in records if r["retrieval"]["results"]]
    edges = [0.0, 0.5, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0001]
    histogram = {f"[{low:.2f},{min(high, 1.0):.2f}{']' if high > 1 else ')'}":
                 sum(1 for s in top1 if low <= s < high)
                 for low, high in zip(edges, edges[1:])}
    outcomes = [r["outcome"] for r in records]
    lookups = [r["cache"] for r in records if r["cache"] in {"HIT", "MISS"}]
    stages = sorted({s for r in records for s in r["latency_ms"]})
    injections: dict[str, int] = {}
    for r in records:
        for action in r["guardrails"]:
            injections[action["rail"]] = injections.get(action["rail"], 0) + 1
    flagged_queries = sum(1 for r in records if r["guardrails"])
    return {
        "window": {"traces": len(records),
                   "first": records[0]["timestamp"] if records else None,
                   "last": records[-1]["timestamp"] if records else None},
        "top1_similarity": {"n": len(top1), "min": percentile(top1, 0), "p25": percentile(top1, .25),
                            "median": percentile(top1, .5), "p75": percentile(top1, .75),
                            "max": percentile(top1, 1), "mean": round(statistics.mean(top1), 4) if top1 else None,
                            "histogram": histogram},
        "outcomes": {o: outcomes.count(o) for o in sorted(set(outcomes))},
        "abstention_rate": round(outcomes.count("abstained") / len(records), 4) if records else None,
        "fallback_rate": round(outcomes.count("fallback") / len(records), 4) if records else None,
        "cache": {"lookups": len(lookups), "hits": lookups.count("HIT"),
                  "hit_rate_of_lookups": round(lookups.count("HIT") / len(lookups), 4) if lookups else None,
                  "hit_rate_of_queries": round(lookups.count("HIT") / len(records), 4) if records else None},
        "latency_ms": {stage: {"n": len(v := [r["latency_ms"][stage] for r in records if stage in r["latency_ms"]]),
                               "p50": percentile(v, .5), "p95": percentile(v, .95)} for stage in stages},
        "injection_flags": {"actions_by_rail": injections, "queries_with_a_flag": flagged_queries},
        "index_generations": sorted({r["index"]["generation"] for r in records if r["index"]["generation"]}),
        "embedding_versions": sorted({f"{r['embedding']['model']}@{r['embedding']['version']}" for r in records}),
    }


def summary(args: argparse.Namespace) -> int:
    records = window(load(args.dir), args.since, args.start, args.end)
    result = summarise(records)
    w = result["window"]
    print(f"Trace summary: {w['traces']} traces from {w['first']} to {w['last']}")
    t = result["top1_similarity"]
    print(f"\nTop-1 retrieval similarity: n={t['n']} min={t['min']} p25={t['p25']} median={t['median']} "
          f"p75={t['p75']} max={t['max']}")
    print("  " + "  ".join(f"{k}:{v}" for k, v in t["histogram"].items()))
    print(f"\nOutcomes: {result['outcomes']}   abstention rate={result['abstention_rate']}   "
          f"fallback rate={result['fallback_rate']}")
    c = result["cache"]
    print(f"Cache: {c['hits']}/{c['lookups']} lookups hit (rate {c['hit_rate_of_lookups']}); "
          f"hit rate over all queries {c['hit_rate_of_queries']}")
    print("\nLatency per stage (ms):   stage          n     p50       p95")
    for stage, v in result["latency_ms"].items():
        print(f"                          {stage:<14} {v['n']:<5} {v['p50']!s:<9} {v['p95']!s}")
    i = result["injection_flags"]
    print(f"\nInjection attempts flagged: {i['actions_by_rail'] or 0} "
          f"({i['queries_with_a_flag']} queries with a flag)")
    print(f"Index generations: {', '.join(result['index_generations'])}")
    print(f"Embedding versions: {', '.join(result['embedding_versions'])}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"\nwritten {args.out}")
    return 0


def listing(args: argparse.Namespace) -> int:
    for r in window(load(args.dir), args.since, args.start, args.end):
        top = r["retrieval"]["results"][0]["score"] if r["retrieval"]["results"] else None
        flags = ",".join(g["rail"] for g in r["guardrails"]) or "-"
        print(f"{r['trace_id']}  {r['timestamp'][:19]}  {r['outcome']:<9} top1={top}  "
              f"cache={r['cache']:<6} rails={flags:<20} {r['query'][:60]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=TRACES)
    parser.add_argument("--context", default="rahbar")
    parser.add_argument("--namespace", default="rahbar")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pull")
    p.add_argument("--from-logs", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("trace_id")
    for name in ("summary", "list"):
        p = sub.add_parser(name)
        p.add_argument("--since", help="e.g. 30m, 2h, 1d", type=lambda v: v if re.fullmatch(r"\d+[mhd]", v)
                       else parser.error("--since takes e.g. 30m, 2h or 1d"))
        p.add_argument("--from", dest="start")
        p.add_argument("--to", dest="end")
        if name == "summary":
            p.add_argument("--out", type=Path)
    args = parser.parse_args()
    return {"pull": pull, "show": show, "summary": summary, "list": listing}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
