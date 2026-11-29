"""Retrieve, validate, and return grounded answers."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import MutableMapping

import httpx
import redis

from ..config import Settings
from ..logjson import request_id_var
from ..providers.llm.base import LLMProvider
from ..providers.llm.prompt import messages as prompt_messages
from ..retrieval.base import Retriever
from ..retrieval.chroma import ChromaRetriever, Evidence, edition
from ..routes.metrics import (ABSTENTIONS, ANSWERS, CACHE, FALLBACKS, GENERATION, INJECTIONS,
                              RETRIEVAL, STAGE_LATENCY, TOP1_SIMILARITY)
from ..schemas import Answer, AskResponse, Passage, RetrievedRef
from . import trace as tracing
from .cache import AnswerCache
from .guardrails import screen_passages, screen_question

log = logging.getLogger("rahbar.answer")

ABSTAIN = "The retrieved university sources do not cover this question."
FALLBACK = "I couldn't verify an answer against the university sources. Please try again."
FOLLOW_UP = re.compile(
    r"^(?:and\b|even if\b|what about\b|how about\b|(?:what|why|how|when|where|can|does|is|do)\b"
    r".{0,45}\b(?:it|that|this|they|those|them)\b)", re.I,
)


def ungrounded(message: str) -> Answer:
    return Answer(reasoning="", answer=message, citations=[],
                  answered_from_context=False, confidence="low")


def valid_grounding(answer: Answer, passages: list[Passage], inline: bool) -> bool:
    available = {(p.source, p.section, p.page) for p in passages}
    cited = {(c.source, c.section, c.page) for c in answer.citations}
    if not answer.answered_from_context:
        return not cited
    if not answer.answer.strip() or not cited or not cited <= available:
        return False
    if not inline:
        return True
    markers = {f"[{source} / {section}]" for source, section, _ in cited}
    pattern = "|".join(re.escape(marker) for marker in sorted(markers))
    lines = [line.strip() for line in answer.answer.splitlines() if line.strip()]
    seen: set[str] = set()
    for line in lines:
        suffix = re.search(rf"(?:\s*(?:{pattern}))+\s*$", line)
        if suffix is None:
            return False
        claim = line[:suffix.start()].strip()
        if not claim or "[" in claim or "]" in claim or re.search(r"[.!?]\s+\w", claim):
            return False
        seen.update(re.findall(pattern, suffix.group()))
    return seen == markers


def generate(
    question: str, passages: list[Passage], provider: LLMProvider,
    trace: tracing.Trace | None = None,
) -> tuple[Answer, bool]:
    if trace is not None:
        trace.set_prompt(prompt_messages(question, passages))
    with GENERATION.time():
        for retry in range(2):
            if trace is not None:
                trace.record["generation"]["attempts"] = retry + 1
            try:
                answer = provider.generate(question, passages)
                if provider.name != "stub" and answer.answered_from_context:
                    claim = answer.answer.strip()
                    if (claim and not re.search(r"[\[\]\r\n]|[.!?]\s+\w", claim)
                            and valid_grounding(answer, passages, inline=False)):
                        markers = dict.fromkeys(
                            f"[{citation.source} / {citation.section}]"
                            for citation in answer.citations
                        )
                        answer = answer.model_copy(update={"answer": " ".join([claim, *markers])})
                if valid_grounding(answer, passages, inline=provider.name != "stub"):
                    if answer.answered_from_context:
                        return answer.model_copy(update={"reasoning": ""}), retry == 0
                    return ungrounded(ABSTAIN), False
                if trace is not None:
                    trace.record["generation"]["errors"].append(
                        {"attempt": retry + 1, "error": "grounding validation failed",
                         "raw_answer": answer.answer[:500],
                         "raw_citations": [c.model_dump() for c in answer.citations]})
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, NotImplementedError) as exc:
                if trace is not None:
                    trace.record["generation"]["errors"].append(
                        {"attempt": retry + 1, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                continue
    FALLBACKS.labels("generation").inc()
    return ungrounded(FALLBACK), False


def record_retrieval(trace: tracing.Trace, passages: list[Passage], evidence: Evidence | None) -> None:
    """Copy what retrieval did into the trace: index, filter, ranked chunks with provenance."""
    metadatas = evidence.metadatas if evidence is not None else [{} for _ in passages]
    if evidence is not None:
        trace.record["index"].update(collection=evidence.collection, generation=evidence.generation,
                                     chunks_sha256=evidence.chunks_sha256, mode=evidence.mode)
        trace.record["retrieval"]["filters"] = evidence.where
        trace.latency_ms.update(evidence.timings_ms)
    trace.record["retrieval"]["results"] = [
        {"rank": rank, "chunk_id": p.chunk_id, "score": round(p.score, 4),
         "doc_id": meta.get("doc_id"), "doc_key": meta.get("doc_key"),
         "doc_version": meta.get("doc_version"), "status": meta.get("status"),
         "source": p.source, "section": p.section, "page": p.page}
        for rank, (p, meta) in enumerate(zip(passages, metadatas), start=1)
    ]


def answer_question(
    question: str, retriever: Retriever, provider: LLMProvider, settings: Settings,
    previous_question: str | None = None,
    response_headers: MutableMapping[str, str] | None = None,
    use_cache: bool = True,
) -> tuple[AskResponse, str]:
    trace = tracing.Trace(request_id_var.get(), question, settings)
    follow_up = bool(FOLLOW_UP.search(question))
    version = edition(question)
    query = question
    if follow_up and previous_question:
        version = version or edition(previous_question)
        query = f"Previous question: {previous_question}\nFollow-up question: {question}"
        trace.record["rewritten_query"] = query
    for action in screen_question(question):
        trace.guardrail(**action)
        INJECTIONS.labels("input").inc()

    cache = None
    passages: list[Passage] = []
    evidence = None
    answer = None
    outcome = "BYPASS"
    try:
        with RETRIEVAL.time(), trace.stage("retrieve"):
            for attempt in range(2):
                try:
                    if isinstance(retriever, ChromaRetriever):
                        evidence = retriever.search(query, settings.top_k, version)
                        passages = evidence.passages
                    else:
                        passages = retriever.retrieve(query, k=settings.top_k)
                    break
                except httpx.ConnectError as exc:
                    # A starved node can drop a DNS lookup or connection for a moment
                    # (seen in baseline run 1); retry once before falling back.
                    if attempt:
                        raise
                    trace.record["generation"]["errors"].append(
                        {"stage": "retrieve", "retried": True, "error": f"ConnectError: {str(exc)[:160]}"})
                    time.sleep(1)
    except (httpx.HTTPError, redis.RedisError, ValueError, TypeError, KeyError, IndexError) as exc:
        FALLBACKS.labels("retrieval").inc()
        trace.record["generation"]["errors"].append({"stage": "retrieve",
                                                     "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        answer = ungrounded(FALLBACK)
    record_retrieval(trace, passages, evidence)
    if passages:
        TOP1_SIMILARITY.observe(passages[0].score)

    with trace.stage("guardrail"):
        screened, actions = screen_passages(passages)
    for action in actions:
        trace.guardrail(**action)
        INJECTIONS.labels("retrieval").inc()
    eligible = [passage for passage in screened if passage.score >= settings.relevance_floor]
    trace.record["reranked_order"] = [p.chunk_id for p in eligible]
    if answer is None and not eligible:
        answer = ungrounded(ABSTAIN)
    if (answer is None and evidence is not None and isinstance(retriever, ChromaRetriever)
            and not follow_up and use_cache and provider.name in {"ollama", "hosted"}):
        with trace.stage("cache"):
            cache = AnswerCache(retriever.redis, settings, evidence, eligible, version, question)
            candidate = cache.get()
        if candidate and candidate.answered_from_context and valid_grounding(
            candidate, eligible, inline=True,
        ):
            answer = candidate
            outcome = "HIT"
            trace.set_prompt(prompt_messages(query, eligible))
        else:
            outcome = "MISS"
        CACHE.labels(outcome.lower()).inc()
    if answer is None:
        with trace.stage("generate"):
            answer, cacheable = generate(query, eligible, provider, trace)
        if cacheable and cache is not None:
            cache.put(answer)
    if answer.answer == ABSTAIN:
        ABSTENTIONS.inc()
    result = ("abstained" if answer.answer == ABSTAIN else
              "fallback" if answer.answer == FALLBACK else "grounded")
    trace.record.update(
        cache=outcome, outcome=result,
        response={"answer": answer.answer, "citations": [c.model_dump() for c in answer.citations],
                  "answered_from_context": answer.answered_from_context,
                  "confidence": answer.confidence},
    )
    record = trace.finish()
    for stage, ms in record["latency_ms"].items():
        STAGE_LATENCY.labels(stage).observe(ms / 1000)
    ANSWERS.labels(result).inc()
    tracing.write(record, settings)
    if response_headers is not None:
        response_headers["X-Trace-Id"] = record["trace_id"]
        response_headers["X-Answer-Outcome"] = result
        if evidence is not None:
            response_headers["X-Index-Generation"] = evidence.generation
            if isinstance(evidence.chunks_sha256, str) and re.fullmatch(
                r"[0-9a-f]{64}", evidence.chunks_sha256,
            ):
                response_headers["X-Index-Chunks-SHA256"] = evidence.chunks_sha256
    log.info(
        "answered",
        extra={
            "retriever": retriever.name,
            "provider": provider.name,
            "top_k": settings.top_k,
            "chunk_ids": [p.chunk_id for p in passages],
            "scores": [round(p.score, 4) for p in passages],
            "answered_from_context": answer.answered_from_context,
            "generation": evidence.generation if evidence else None,
            "cache": outcome,
            "follow_up": follow_up,
        },
    )
    return AskResponse(
        request_id=request_id_var.get(),
        answer=answer.answer,
        citations=answer.citations,
        answered_from_context=answer.answered_from_context,
        confidence=answer.confidence,
        retrieved=[
            RetrievedRef(
                chunk_id=p.chunk_id, source=p.source, section=p.section, page=p.page, score=p.score,
            )
            for p in passages
        ],
        provider=provider.name,
    ), outcome
