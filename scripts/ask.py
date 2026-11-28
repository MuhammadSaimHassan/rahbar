#!/usr/bin/env python3
"""Ask the API one question and print the answer, citations and index headers.

    python scripts/ask.py "What CGPA avoids academic warning?" [--api http://localhost:8001]
"""

from __future__ import annotations

import argparse
import sys
import time

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--api", default="http://localhost:8001")
    parser.add_argument("--previous", help="previous question, for a follow-up")
    args = parser.parse_args()
    started = time.perf_counter()
    payload = {"question": args.question}
    if args.previous:
        payload["previous_question"] = args.previous
    reply = httpx.post(f"{args.api.rstrip('/')}/api/ask", json=payload, timeout=300)
    reply.raise_for_status()
    body = reply.json()
    print(f"Q: {args.question}")
    print(f"A: {body['answer']}")
    for citation in body["citations"]:
        print(f"   cites {citation['source']} p{citation.get('page')} / {citation['section']}")
    print(f"   trace={reply.headers.get('X-Trace-Id')} cache={reply.headers.get('X-Cache')} "
          f"outcome={reply.headers.get('X-Answer-Outcome')} "
          f"generation={reply.headers.get('X-Index-Generation')} "
          f"seconds={time.perf_counter() - started:.1f}")
    for ref in body["retrieved"][:3]:
        print(f"   retrieved {ref['score']:.3f} {ref['source']} p{ref.get('page')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
