"""POST /api/ask and POST /api/retrieve. The Ingress sends /api/* here unchanged."""

from __future__ import annotations

import time

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from ..retrieval.chroma import ChromaRetriever, edition
from ..schemas import AskRequest, AskResponse
from ..services.answer import answer_question

router = APIRouter(prefix="/api")


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request, response: Response) -> AskResponse:
    state = request.app.state
    headers: dict[str, str] = {}
    # Evaluation runs send X-Cache-Bypass: 1 so a repeated suite measures generation,
    # not the answer cache (Part B stochasticity and latency).
    bypass = request.headers.get("X-Cache-Bypass") == "1"
    result, cache_status = answer_question(
        body.question, state.retriever, state.provider, state.settings, body.previous_question,
        response_headers=headers, use_cache=not bypass,
    )
    response.headers.update(headers)
    response.headers["X-Cache"] = cache_status
    return result


class RetrieveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    k: int = Field(default=5, ge=1, le=20)
    include_text: bool = False


@router.post("/retrieve")
def retrieve(body: RetrieveRequest, request: Request) -> dict:
    """Retrieval only, through the same retriever, filter and index as /api/ask.

    Component-level evaluation (Part B) scores this without paying for generation.
    """
    state = request.app.state
    retriever = state.retriever
    started = time.perf_counter()
    if isinstance(retriever, ChromaRetriever):
        evidence = retriever.search(body.question, body.k, edition(body.question))
        rows = [{"chunk_id": p.chunk_id, "source": p.source, "section": p.section, "page": p.page,
                 "score": p.score, "doc_id": meta.get("doc_id"), "doc_version": meta.get("doc_version"),
                 "status": meta.get("status"), **({"text": p.text} if body.include_text else {})}
                for p, meta in zip(evidence.passages, evidence.metadatas)]
        return {"retrieved": rows, "filters": evidence.where, "collection": evidence.collection,
                "embed_model": state.settings.embed_model,
                "generation": evidence.generation, "timings_ms": evidence.timings_ms,
                "ms": round((time.perf_counter() - started) * 1000, 1)}
    passages = retriever.retrieve(body.question, k=body.k)
    return {"retrieved": [p.model_dump(exclude=None if body.include_text else {"text"}) for p in passages],
            "filters": None,
            "collection": None, "generation": None, "timings_ms": {},
            "ms": round((time.perf_counter() - started) * 1000, 1)}
