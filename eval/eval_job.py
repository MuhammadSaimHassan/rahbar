#!/usr/bin/env python3
"""Entrypoint of the evaluation Job (Assignment 3, Part F2).

    MODE=gate      run the Part B suite against $API_URL, then apply the release gate
                   ($THRESHOLDS, from the ConfigMap release-gate) against $RESULTS_DIR/baseline.json;
                   the Job fails when the gate fails
    MODE=baseline  run the suite and promote its result to $RESULTS_DIR/baseline.json
    MODE=gate-only re-apply the gate to the newest result for $LABEL without re-running the
                   suite (shows that a ConfigMap threshold change alone changes the outcome)

Results are written to $RESULTS_DIR (a PersistentVolumeClaim). Extra suite options can be
passed in $SUITE_ARGS (e.g. "--only o01,a01").
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(command: list[str]) -> int:
    print("$ " + " ".join(command), flush=True)
    return subprocess.call(command)


def main() -> int:
    mode = os.environ.get("MODE", "gate")
    api = os.environ.get("API_URL", "http://api:8000")
    label = os.environ.get("LABEL", "candidate")
    results = Path(os.environ.get("RESULTS_DIR", "/results"))
    thresholds = os.environ.get("THRESHOLDS", "/config/gate.yaml")
    baseline = results / "baseline.json"
    results.mkdir(parents=True, exist_ok=True)
    python = sys.executable
    if mode != "gate-only":
        before = set(results.glob(f"*-{label}.json"))
        code = run([python, str(HERE / "suite.py"), "--api", api, "--label", label,
                    "--ollama", os.environ.get("OLLAMA_URL", "http://host.minikube.internal:11434"),
                    "--out-dir", str(results), *shlex.split(os.environ.get("SUITE_ARGS", ""))])
        if code:
            print(f"suite failed with exit code {code}")
            return code
        new = sorted(set(results.glob(f"*-{label}.json")) - before)
        if not new:
            print("suite wrote no result file")
            return 2
        result = new[-1]
    else:
        candidates = sorted(p for p in results.glob(f"*-{label}.json"))
        if not candidates:
            print(f"no result for label {label} in {results}")
            return 2
        result = candidates[-1]
    if mode == "baseline":
        shutil.copyfile(result, baseline)
        print(f"baseline promoted: {result.name} -> {baseline}")
        return 0
    if not baseline.exists():
        print(f"no baseline at {baseline}; run the baseline Job first")
        return 2
    return run([python, str(HERE / "gate.py"), str(result), "--baseline", str(baseline),
                "--thresholds", thresholds])


if __name__ == "__main__":
    sys.exit(main())
