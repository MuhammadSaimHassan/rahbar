#!/usr/bin/env python3
"""Apply an evaluation Job manifest, wait for it, print its logs, exit with its result.

    python scripts/run_eval_job.py k8s/eval-candidate-job.yaml
    python scripts/run_eval_job.py k8s/gate-job.yaml
    python scripts/run_eval_job.py k8s/eval-baseline-job.yaml --suite-args "--only o01,a01"

Equivalent to `kubectl delete job <name>; kubectl apply -f <file>; kubectl logs -f job/<name>`,
but polls the Job status (a dropped watch connection cannot hang it) and returns the Job's
exit status, so a failing release gate fails this command too.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--context", default="rahbar")
    parser.add_argument("--suite-args", help="override SUITE_ARGS (e.g. a question subset)")
    parser.add_argument("--label", help="override LABEL (names the result file)")
    parser.add_argument("--timeout", type=int, default=10800)
    args = parser.parse_args()
    job = yaml.safe_load(args.manifest.read_text(encoding="utf-8"))
    name, namespace = job["metadata"]["name"], job["metadata"].get("namespace", "rahbar")
    for env in job["spec"]["template"]["spec"]["containers"][0]["env"]:
        if env["name"] == "SUITE_ARGS" and args.suite_args is not None:
            env["value"] = args.suite_args
        if env["name"] == "LABEL" and args.label:
            env["value"] = args.label
    kubectl = ["kubectl", f"--context={args.context}", "-n", namespace]
    subprocess.run([*kubectl, "delete", "job", name, "--ignore-not-found"], check=True)
    subprocess.run([*kubectl, "apply", "-f", "-"], input=json.dumps(job), text=True, check=True)
    deadline, status = time.time() + args.timeout, {}
    while time.time() < deadline:
        reply = subprocess.run([*kubectl, "get", "job", name, "-o", "json"], capture_output=True, text=True)
        if reply.returncode == 0:
            status = json.loads(reply.stdout).get("status", {})
            if status.get("succeeded") or status.get("failed"):
                break
        time.sleep(10)
    logs = subprocess.run([*kubectl, "logs", f"job/{name}", "--tail=-1"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    print(logs.stdout)
    ok = bool(status.get("succeeded"))
    print(f"job/{name}: {'Complete' if ok else 'Failed' if status.get('failed') else 'timed out'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
