#!/usr/bin/env python3
"""Part F5: summarise `kubectl top pod` samples (scripts/sample_resources.ps1) per component.

    python scripts/summarize_resources.py eval/results/resources/top-samples.txt \
        --out eval/results/resources/f5-resources.json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


def component(pod: str) -> str:
    if pod.startswith("api-candidate"):
        return "api-candidate"
    for prefix in ("eval-candidate", "eval-baseline", "eval-after", "eval", "ingest", "chroma",
                   "redis", "ui", "lake-browser", "api"):
        if pod == prefix or pod.startswith(prefix + "-"):
            return prefix
    return pod


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("samples", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    cpu: dict[str, list[float]] = defaultdict(list)
    mem: dict[str, list[float]] = defaultdict(list)
    stamps = []
    for line in args.samples.read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"(\S+)\s+(\S+)\s+(\d+)m\s+(\d+)Mi", line)
        if not m:
            continue
        stamps.append(m.group(1))
        c = component(m.group(2))
        cpu[c].append(float(m.group(3)))
        mem[c].append(float(m.group(4)))
    summary = {c: {"samples": len(cpu[c]),
                   "cpu_m": {"p50": pct(cpu[c], .5), "p95": pct(cpu[c], .95), "max": max(cpu[c])},
                   "memory_mi": {"p50": pct(mem[c], .5), "p95": pct(mem[c], .95), "max": max(mem[c])}}
               for c in sorted(cpu)}
    out = {"source": str(args.samples).replace("\\", "/"), "from": min(stamps), "to": max(stamps),
           "note": "per-pod kubectl top samples every ~30 s; LLM and embedding run on host Ollama, "
                   "so in-cluster CPU excludes model inference",
           "components": summary}
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"{'component':16} {'n':>5} {'cpu p50':>8} {'p95':>6} {'max':>6} {'mem p50':>8} {'p95':>6} {'max':>6}")
    for c, s in summary.items():
        print(f"{c:16} {s['samples']:5} {s['cpu_m']['p50']:8.0f} {s['cpu_m']['p95']:6.0f} {s['cpu_m']['max']:6.0f}"
              f" {s['memory_mi']['p50']:8.0f} {s['memory_mi']['p95']:6.0f} {s['memory_mi']['max']:6.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
