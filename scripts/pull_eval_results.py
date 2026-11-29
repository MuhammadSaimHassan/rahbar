#!/usr/bin/env python3
"""Copy suite results, the promoted baseline and gate decisions from the eval-results PVC
into eval/results/cluster/ (through the lake-browser Pod), so they can be committed.

    python scripts/pull_eval_results.py
"""

from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--context", default="rahbar")
    parser.add_argument("--namespace", default="rahbar")
    parser.add_argument("--out", type=Path, default=ROOT / "eval" / "results" / "cluster")
    args = parser.parse_args()
    base = ["kubectl", f"--context={args.context}", "-n", args.namespace]
    pod = subprocess.run([*base, "get", "pod", "-l", "app=lake-browser", "-o",
                          "jsonpath={.items[0].metadata.name}"], capture_output=True, text=True,
                         check=True).stdout.strip()
    archive = subprocess.run([*base, "exec", pod, "--", "tar", "-cf", "-", "-C", "/data/eval-results", "."],
                             capture_output=True, check=True).stdout
    args.out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(args.out, filter="data")
    files = sorted(p.name for p in args.out.iterdir())
    print(f"{len(files)} files in {args.out.relative_to(ROOT)}: {', '.join(files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
