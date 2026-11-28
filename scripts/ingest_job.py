#!/usr/bin/env python3
"""Run the RAGOps ingestion as a one-off Kubernetes Job, from the CronJob's template.

    python scripts/ingest_job.py --inbox /corpus                         # batch A
    python scripts/ingest_job.py --inbox /corpus-batches/batch-b         # batch B
    python scripts/ingest_job.py --inbox /data/lake/inbox                # copied-in batch
    python scripts/ingest_job.py --delete grading-page
    python scripts/ingest_job.py --restore grading-page@snapshot-2026-11-04
    python scripts/ingest_job.py --audit

Everything after the options is passed to `python -m pipeline.ingest`. The Job has the
same image, volumes, limits and labels (so the same NetworkPolicies) as the CronJob,
which keeps a single definition of the only vector-store writer. The script waits for
the Job, prints its logs, and exits with the Job's result.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time


def kubectl(context: str, namespace: str, *args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["kubectl", f"--context={context}", "-n", namespace, *args],
                            input=stdin, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"kubectl {' '.join(args)} failed")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--context", default="rahbar")
    parser.add_argument("--namespace", default="rahbar")
    parser.add_argument("--cronjob", default="ingest")
    parser.add_argument("--timeout", type=int, default=7200, help="seconds to wait")
    parser.add_argument("--no-wait", action="store_true")
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE",
                        help="override a ConfigMap setting for this Job, e.g. a candidate's "
                             "CHROMA_COLLECTION, CHUNK_SIZE or EMBED_MODEL (repeatable)")
    known, ingest_args = parser.parse_known_args()
    if not ingest_args:
        parser.error("pass ingestion arguments, e.g. --inbox /corpus or --audit")
    ctx, ns = known.context, known.namespace
    cron = json.loads(kubectl(ctx, ns, "get", "cronjob", known.cronjob, "-o", "json"))
    spec = cron["spec"]["jobTemplate"]["spec"]
    container = spec["template"]["spec"]["containers"][0]
    container["args"] = ingest_args
    overrides = dict(item.split("=", 1) for item in known.env)
    if overrides:
        container["env"] = [*container.get("env", []),
                            *({"name": k, "value": v} for k, v in overrides.items())]
    label = re.sub(r"[^a-z0-9]+", "-", ingest_args[0].lstrip("-").lower())[:12]
    if "CHROMA_COLLECTION" in overrides:
        label = re.sub(r"[^a-z0-9]+", "-", overrides["CHROMA_COLLECTION"].lower())[:14] + "-" + label[:6]
    name = f"ingest-{label}-{time.strftime('%m%d-%H%M%S')}"
    job = {"apiVersion": "batch/v1", "kind": "Job",
           "metadata": {"name": name, "labels": {"app": "indexer", "role": "ingest"},
                        "annotations": {"rahbar/args": " ".join(ingest_args),
                                        "rahbar/env": " ".join(known.env)}},
           "spec": spec}
    print(kubectl(ctx, ns, "create", "-f", "-", stdin=json.dumps(job)).strip())
    if known.no_wait:
        return 0
    deadline = time.time() + known.timeout
    while time.time() < deadline:
        status = json.loads(kubectl(ctx, ns, "get", "job", name, "-o", "json"))["status"]
        if status.get("succeeded") or status.get("failed"):
            break
        time.sleep(5)
    print(kubectl(ctx, ns, "logs", f"job/{name}", "--tail=-1"))
    ok = bool(status.get("succeeded"))
    print(f"job/{name}: {'Complete' if ok else 'Failed' if status.get('failed') else 'timed out'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
