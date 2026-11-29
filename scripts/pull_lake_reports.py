#!/usr/bin/env python3
"""Copy the data lake's per-run reports (and a manifest summary) into eval/results/lake/.

    python scripts/pull_lake_reports.py

The reports are written by the ingestion Job onto the lake PVC; this reads them through
the lake-browser Pod so the result files can be committed (Assignment 3 submission).
The manifest summary omits the document vectors.
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def kubectl(args: list[str], context: str, namespace: str) -> bytes:
    result = subprocess.run(["kubectl", f"--context={context}", "-n", namespace, *args],
                            capture_output=True)
    if result.returncode != 0:
        raise SystemExit(result.stderr.decode(errors="replace").strip())
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--context", default="rahbar")
    parser.add_argument("--namespace", default="rahbar")
    parser.add_argument("--out", type=Path, default=ROOT / "eval" / "results" / "lake")
    args = parser.parse_args()
    pod = kubectl(["get", "pod", "-l", "app=lake-browser", "-o", "jsonpath={.items[0].metadata.name}"],
                  args.context, args.namespace).decode().strip()
    archive = kubectl(["exec", pod, "--", "tar", "-cf", "-", "-C", "/data/lake", "reports"],
                      args.context, args.namespace)
    args.out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(args.out, filter="data")
    names = kubectl(["exec", pod, "--", "ls", "/data/lake/state"], args.context,
                    args.namespace).decode().split()
    for name in [n for n in names if n.startswith("manifest") and n.endswith(".json")]:
        manifest = json.loads(kubectl(["exec", pod, "--", "cat", f"/data/lake/state/{name}"],
                                      args.context, args.namespace))
        summary = {
            "documents": {key: {k: v for k, v in rec.items() if k not in {"vector", "chunk_ids"}}
                          | {"chunks": len(rec["chunk_ids"])}
                          for key, rec in manifest["documents"].items()},
            "quarantine": manifest["quarantine"],
            "history": manifest.get("history", []),
        }
        target = args.out / name.replace("manifest", "manifest-summary", 1)
        target.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    runs = sorted(p.name for p in (args.out / "reports").iterdir())
    print(f"{len(runs)} run reports in {args.out.relative_to(ROOT)}/reports: {', '.join(runs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
