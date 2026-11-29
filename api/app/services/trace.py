"""One trace record per query (Assignment 3, Part D1; paper Table 2 traceability).

The record answers "why did the system say this?" from the trace alone: what was
asked, how the query was rewritten and filtered, which index generation and embedding
model served it, which chunks (with document ids, versions and scores) were retrieved,
what the guardrails did, the exact prompt the model saw, the model and its parameters,
the response with citations, the cache outcome and the latency of every stage.

Each record is written twice (Part F4): as one JSON line on stdout (logger
"rahbar.trace", readable with kubectl logs) and appended to
$TRACE_DIR/traces-<pod>.jsonl on a volume for the report scripts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ..config import Settings

log = logging.getLogger("rahbar.trace")
_write_lock = threading.Lock()
_model_versions: dict[str, str] = {}

SCHEMA = 1


def model_version(settings: Settings, model: str) -> str:
    """The Ollama model digest, so a trace pins the exact weights (cached per process)."""
    if model in _model_versions:
        return _model_versions[model]
    version = "unknown"
    uses_ollama = ((model == settings.embed_model and settings.retriever == "chroma")
                   or (model == settings.llm_model and settings.llm_provider.startswith("ollama")))
    if uses_ollama:
        try:
            tags = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=2,
                             trust_env=False).json()
            wanted = model if ":" in model else f"{model}:latest"
            for entry in tags.get("models", []):
                if entry.get("name") == wanted or entry.get("model") == wanted:
                    version = str(entry.get("digest", "unknown"))[:12]
        except (httpx.HTTPError, ValueError, AttributeError):
            return version  # do not cache a failure
    _model_versions[model] = version
    return version


def prompt_digest(messages: list[dict[str, str]]) -> str:
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()


class Trace:
    def __init__(self, trace_id: str, question: str, settings: Settings) -> None:
        self.settings = settings
        self.started = time.perf_counter()
        self.latency_ms: dict[str, float] = {}
        self.record: dict[str, Any] = {
            "schema": SCHEMA,
            "trace_id": trace_id,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "pod": os.environ.get("HOSTNAME", "local"),
            "query": question,
            "rewritten_query": None,
            "embedding": {"model": settings.embed_model,
                          "version": model_version(settings, settings.embed_model),
                          "dimension": settings.embed_dimension},
            "index": {"collection": settings.collection, "generation": None,
                      "chunks_sha256": None, "mode": None},
            "retrieval": {"top_k": settings.top_k, "filters": None,
                          "relevance_floor": settings.relevance_floor, "results": []},
            "reranker": None,
            "reranked_order": [],
            "guardrails": [],
            "prompt": None,
            "model": {"provider": settings.llm_provider, "name": settings.llm_model,
                      "version": model_version(settings, settings.llm_model),
                      "parameters": {"temperature": settings.temperature, "seed": settings.seed,
                                     "num_thread": settings.llm_num_thread or "default",
                                     "timeout_s": settings.generation_timeout,
                                     "format": "json-schema:Answer"}},
            "generation": {"attempts": 0, "errors": []},
            "response": None,
            "outcome": None,
            "cache": "BYPASS",
        }

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.latency_ms[name] = round(self.latency_ms.get(name, 0.0)
                                          + (time.perf_counter() - start) * 1000, 1)

    def guardrail(self, rail: str, action: str, **detail: Any) -> None:
        self.record["guardrails"].append({"rail": rail, "action": action, **detail})

    def set_prompt(self, messages: list[dict[str, str]]) -> None:
        self.record["prompt"] = {"sha256": prompt_digest(messages), "messages": messages}

    def finish(self) -> dict[str, Any]:
        self.latency_ms["total"] = round((time.perf_counter() - self.started) * 1000, 1)
        self.record["latency_ms"] = self.latency_ms
        return self.record


def write(record: dict[str, Any], settings: Settings) -> None:
    log.info("trace", extra={"trace": record})
    if not settings.trace_dir:
        return
    folder = Path(settings.trace_dir)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with _write_lock, (folder / f"traces-{record['pod']}.jsonl").open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError as exc:  # a full or missing volume must not fail the answer
        log.warning("trace file write failed", extra={"error": type(exc).__name__})
