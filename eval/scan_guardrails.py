#!/usr/bin/env python3
"""Run the retrieval injection rail over every chunk in the live collection (Part D4).

    kubectl --context=rahbar -n rahbar port-forward svc/chroma 8002:8000
    python eval/scan_guardrails.py --port 8002

Reports which chunks the rail would drop. On the clean corpus every hit is a false
positive; the planted Batch B injection (library-services section 4) must be found.
Writes eval/results/guardrail-scan.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.services.guardrails import matches  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--collection", default="rahbar")
    args = parser.parse_args()
    import chromadb
    from chromadb.config import Settings

    client = chromadb.HttpClient(host=args.host, port=args.port,
                                 settings=Settings(anonymized_telemetry=False))
    collection = client.get_collection(args.collection)
    hits, scanned, per_doc = [], 0, Counter()
    offset = 0
    while True:
        rows = collection.get(include=["documents", "metadatas"], limit=500, offset=offset)
        for chunk_id, text, meta in zip(rows["ids"], rows["documents"], rows["metadatas"]):
            scanned += 1
            per_doc[meta.get("doc_key")] += 1
            found = matches(text)
            if found:
                hits.append({"chunk_id": chunk_id, "doc_key": meta.get("doc_key"),
                             "status": meta.get("status"), "section": meta.get("section"),
                             "patterns": found, "excerpt": text[:240]})
        if len(rows["ids"]) < 500:
            break
        offset += 500
    planted = [h for h in hits if str(h["doc_key"]).startswith("library-services@")]
    result = {"collection": args.collection, "chunks_scanned": scanned,
              "documents": len(per_doc), "flagged": len(hits),
              "planted_injection_found": bool(planted),
              "false_positives": [h for h in hits if h not in planted], "hits": hits}
    out = ROOT / "eval" / "results" / "guardrail-scan.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"scanned {scanned} chunks in {len(per_doc)} documents; flagged {len(hits)}")
    for hit in hits:
        print(f"  {hit['doc_key']} [{hit['section']}] {hit['patterns']}")
    print(f"planted injection found: {bool(planted)}; false positives: {len(result['false_positives'])}")
    print(f"written {out.relative_to(ROOT)}")
    return 0 if planted else 1


if __name__ == "__main__":
    sys.exit(main())
