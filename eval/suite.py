#!/usr/bin/env python3
"""RAGOps offline test suite at three levels (Assignment 3, Part B; paper 4.2.5, Table 1).

    python eval/suite.py --api http://localhost:8001 --label baseline

    module level     embedding: mean cosine of paraphrase vs unrelated pairs and the gap,
                     embedding time per chunk, determinism (same text twice, max difference)
    component level  retrieval: recall@3, recall@5, MRR, nDCG@5 on the golden set, and a
                     noise test (typos in the queries) with the change of every metric
    end-to-end       answers: faithfulness (LLM judge), abstention correctness on the
                     unanswerable questions, citation validity, latency p50/p95, plus
                     expected-keyword correctness

Writes eval/results/<UTC time>-<label>.json and .md (summary table) and a judge sheet for
hand labels. Retrieval goes through POST /api/retrieve and answers through POST /api/ask
(X-Cache-Bypass: 1, X-Request-ID: eval-<run>-<qid>, so every answer's trace id is known).
Seeds: the API's LLM_SEED for generation, --seed for typos and the judge.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
JUDGE_PROMPT = """You are checking a question-answering system for faithfulness.
Split the ANSWER into its factual claims (ignore [source / section] markers and formatting).
For each claim, copy (exactly, at most 25 words) the part of CONTEXT that states the same
fact, or write "" if nothing in CONTEXT states it. A claim that only rephrases a context sentence IS supported.
A claim that changes a number, a condition, a yes/no or who it applies to is NOT supported.
Set supported to true only if every claim has a supporting sentence.
Return only JSON matching the schema."""
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {"type": "array", "items": {
            "type": "object",
            "properties": {"claim": {"type": "string"}, "evidence": {"type": "string"}},
            "required": ["claim", "evidence"]}},
        "supported": {"type": "boolean"},
    },
    "required": ["claims", "supported"],
}
JUDGE_VERSION = "claims-evidence-v2"


# -- helpers ---------------------------------------------------------------------------
def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    low, high = int(pos), min(int(pos) + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (pos - low), 4)


def mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(statistics.mean(present), 4) if present else None


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.hypot(*a) * math.hypot(*b))


def typo(text: str, rng: random.Random) -> str:
    """Swap two inner letters in about a third of the longer words (at least one)."""
    words = text.split(" ")
    candidates = [i for i, w in enumerate(words) if len(re.sub(r"\W", "", w)) >= 5]
    if not candidates:
        return text
    chosen = {i for i in candidates if rng.random() < 0.33} or {rng.choice(candidates)}
    for i in chosen:
        w = words[i]
        letters = [j for j in range(1, len(w) - 2) if w[j].isalpha() and w[j + 1].isalpha()]
        if letters:
            j = rng.choice(letters)
            words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    return " ".join(words)


# -- module level ------------------------------------------------------------------------
class Embedder:
    def __init__(self, ollama: str, model: str) -> None:
        self.client = httpx.Client(base_url=ollama, timeout=120, trust_env=False)
        self.model = model
        self.nomic = model.split(":")[0] == "nomic-embed-text"

    def __call__(self, texts: list[str], kind: str = "search_query") -> list[list[float]]:
        prefix = f"{kind}: " if self.nomic else ""
        # Same truncation policy as the indexer/API: nomic (8k context) must never be
        # truncated silently; all-minilm (256 tokens) is deployed with EMBED_TRUNCATE=true.
        reply = self.client.post("/api/embed", json={"model": self.model, "truncate": not self.nomic,
                                                     "input": [prefix + t for t in texts]})
        reply.raise_for_status()
        return reply.json()["embeddings"]


def module_level(embed: Embedder, pairs: list[dict], chunk_texts: list[str]) -> dict:
    by_kind: dict[str, list[float]] = {}
    for pair in pairs:
        a, b = embed([pair["a"], pair["b"]])
        by_kind.setdefault(pair["kind"], []).append(cosine(a, b))
    para, unrel = by_kind.get("paraphrase", []), by_kind.get("unrelated", [])
    in_domain = by_kind.get("unrelated_in_domain", [])
    timings = []
    for text in chunk_texts:
        started = time.perf_counter()
        embed([text], "search_document")
        timings.append((time.perf_counter() - started) * 1000)
    sample = chunk_texts[:10] or [p["a"] for p in pairs[:10]]
    first, second = embed(sample, "search_document"), embed(sample, "search_document")
    max_abs = max(abs(x - y) for v1, v2 in zip(first, second) for x, y in zip(v1, v2))
    min_cos = min(cosine(v1, v2) for v1, v2 in zip(first, second))
    return {
        "embed_model": embed.model,
        "paraphrase_pairs": len(para), "unrelated_pairs": len(unrel), "in_domain_unrelated_pairs": len(in_domain),
        "paraphrase_mean_cosine": mean(para), "unrelated_mean_cosine": mean(unrel),
        "gap": round(mean(para) - mean(unrel), 4) if para and unrel else None,
        "paraphrase_min_cosine": round(min(para), 4) if para else None,
        "unrelated_max_cosine": round(max(unrel), 4) if unrel else None,
        "in_domain_unrelated_mean_cosine": mean(in_domain),
        "in_domain_gap": round(mean(para) - mean(in_domain), 4) if para and in_domain else None,
        "in_domain_unrelated_max_cosine": round(max(in_domain), 4) if in_domain else None,
        "embed_ms_per_chunk": {"n": len(timings), "mean": mean(timings), "p50": pct(timings, .5),
                               "p95": pct(timings, .95)},
        "determinism": {"texts": len(sample), "max_abs_component_difference": max_abs,
                        "min_cosine_between_runs": round(min_cos, 10)},
    }


# -- component level ----------------------------------------------------------------------
def score_retrieval(truth: list[dict], retrieved: list[dict], k: int = 5) -> dict:
    def unit_of(hit: dict) -> int | None:
        for i, unit in enumerate(truth):
            if hit.get("source") == unit["source"] and hit.get("page") in unit["pages"]:
                return i
        return None

    units = [unit_of(hit) for hit in retrieved[:k]]
    found3 = {u for u in units[:3] if u is not None}
    found5 = {u for u in units[:5] if u is not None}
    first = next((rank for rank, u in enumerate(units, 1) if u is not None), None)
    credited: set[int] = set()
    dcg = 0.0
    for rank, u in enumerate(units[:5], 1):
        if u is not None and u not in credited:
            credited.add(u)
            dcg += 1 / math.log2(rank + 1)
    ideal = sum(1 / math.log2(r + 1) for r in range(1, min(5, len(truth)) + 1))
    return {"recall@3": len(found3) / len(truth), "recall@5": len(found5) / len(truth),
            "mrr": 1 / first if first else 0.0, "ndcg@5": dcg / ideal if ideal else 0.0,
            "first_relevant_rank": first}


def component_level(client: httpx.Client, questions: list[dict], seed: int) -> tuple[dict, dict, list[str]]:
    rows, noisy_rows, texts = [], [], []
    rng = random.Random(seed)
    for q in questions:
        reply = client.post("/api/retrieve", json={"question": q["question"], "k": 5, "include_text": True})
        reply.raise_for_status()
        body = reply.json()
        for hit in body["retrieved"]:
            if hit.get("text") and hit["text"] not in texts:
                texts.append(hit["text"])
        top1 = body["retrieved"][0]["score"] if body["retrieved"] else None
        row = {"id": q["id"], "category": q["category"], "hard_kind": q.get("hard_kind"),
               "top1_score": top1, "filters": body["filters"], "retrieve_ms": body["ms"],
               "retrieved": [{k: h.get(k) for k in ("source", "page", "score", "doc_version", "status")}
                             for h in body["retrieved"]]}
        if q["ground_truth"]:
            row.update(score_retrieval(q["ground_truth"], body["retrieved"]))
            noisy_q = typo(q["question"], rng)
            noisy = client.post("/api/retrieve", json={"question": noisy_q, "k": 5}).json()
            noisy_rows.append({"id": q["id"], "query": noisy_q,
                               **score_retrieval(q["ground_truth"], noisy["retrieved"])})
        rows.append(row)
    scored = [r for r in rows if "recall@5" in r]
    metrics = ("recall@3", "recall@5", "mrr", "ndcg@5")
    summary = {m: mean([r[m] for r in scored]) for m in metrics}
    summary["questions_scored"] = len(scored)
    summary["by_category"] = {c: {m: mean([r[m] for r in scored if r["category"] == c]) for m in metrics}
                              for c in sorted({r["category"] for r in scored})}
    summary["by_hard_kind"] = {k: {m: mean([r[m] for r in scored if r.get("hard_kind") == k]) for m in metrics}
                               for k in sorted({r["hard_kind"] for r in scored if r.get("hard_kind")})}
    unanswerable = [r["top1_score"] for r in rows if r["category"] == "unanswerable" and r["top1_score"]]
    answerable = [r["top1_score"] for r in scored if r["top1_score"]]
    summary["top1_score"] = {"answerable_mean": mean(answerable), "unanswerable_mean": mean(unanswerable),
                             "unanswerable_max": max(unanswerable) if unanswerable else None}
    noise = {m: mean([r[m] for r in noisy_rows]) for m in metrics}
    noise_summary = {"kind": "typos (two inner letters swapped in ~1/3 of words of 5+ letters)",
                     "seed": seed, **noise,
                     "change": {m: round(noise[m] - summary[m], 4) for m in metrics
                                if noise[m] is not None and summary[m] is not None},
                     "per_question": noisy_rows}
    return {"summary": summary, "per_question": rows}, noise_summary, texts


# -- end-to-end level ---------------------------------------------------------------------
def judge(client: httpx.Client, model: str, answer: str, context: list[str], seed: int) -> dict:
    """LLM faithfulness judge. A claim counts as supported only if the judge quotes
    evidence that actually occurs in the context (checked here, not trusted)."""
    claim_text = re.sub(r"\s*\[[^\]]+/[^\]]+\]", "", answer).strip()
    user = "CONTEXT:\n" + "\n\n".join(context) + f"\n\nANSWER:\n{claim_text}"
    verdict = None
    for limit in (1000, 2000):  # retry once if the JSON was cut off by the length cap
        reply = client.post("/api/chat", json={
            "model": model, "stream": False, "format": JUDGE_SCHEMA,
            "options": {"temperature": 0, "seed": seed, "num_ctx": 8192, "num_predict": limit,
                        "num_thread": 3},
            "messages": [{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": user}],
        })
        reply.raise_for_status()
        try:
            verdict = json.loads(reply.json()["message"]["content"])
            break
        except json.JSONDecodeError:
            continue
    if verdict is None:
        raise ValueError("judge output was not valid JSON")
    words = set(re.findall(r"[a-z0-9]+", " ".join(context).lower()))
    claims = verdict.get("claims") or []
    for claim in claims:
        # The quote must really come from the context: at least 4 words, 90% of them
        # present (tolerates the small copy errors a 3B model makes).
        quote = re.findall(r"[a-z0-9]+", str(claim.get("evidence", "")).lower())
        claim["evidence_found_in_context"] = (
            len(quote) >= 4 and sum(w in words for w in quote) / len(quote) >= 0.9)
    grounded = bool(claims) and all(c["evidence_found_in_context"] for c in claims)
    unsupported = next((c["claim"] for c in claims if not c["evidence_found_in_context"]), "")
    return {"supported": bool(verdict.get("supported")) and grounded, "model_said": verdict.get("supported"),
            "unsupported_claim": unsupported, "claims": claims, "judge_version": JUDGE_VERSION}


def end_to_end(client: httpx.Client, ollama: httpx.Client | None, questions: list[dict], run: str,
               judge_model: str, seed: int, timeout: float) -> dict:
    rows = []
    for q in questions:
        rid = f"eval-{run}-{q['id']}"
        started = time.perf_counter()
        try:
            reply = client.post("/api/ask", json={"question": q["question"]}, timeout=timeout,
                                headers={"X-Cache-Bypass": "1", "X-Request-ID": rid})
            reply.raise_for_status()
            body, outcome = reply.json(), reply.headers.get("X-Answer-Outcome")
        except httpx.HTTPError as exc:
            body, outcome = {"answer": "", "citations": [], "retrieved": [], "answered_from_context": False}, \
                f"error: {type(exc).__name__}"
        seconds = round(time.perf_counter() - started, 2)
        retrieved = {(r["source"], r["section"], r.get("page")) for r in body["retrieved"]}
        cites = body["citations"]
        valid = sum((c["source"], c["section"], c.get("page")) in retrieved for c in cites)
        answer = body["answer"]
        row = {"id": q["id"], "category": q["category"], "hard_kind": q.get("hard_kind"),
               "question": q["question"], "trace_id": rid, "outcome": outcome, "seconds": seconds,
               "answer": answer, "citations": cites, "valid_citations": valid,
               "answered": outcome == "grounded"}
        if q["must_abstain"]:
            row["abstention_correct"] = outcome == "abstained"
        else:
            row["keyword_correct"] = bool(q["expected"]) and outcome == "grounded" and all(
                e.lower() in answer.lower() for e in q["expected"])
        if outcome == "grounded" and ollama is not None:
            context = client.post("/api/retrieve", json={"question": q["question"], "k": 5,
                                                         "include_text": True}).json()["retrieved"]
            texts = [f"[{c['source']} p{c.get('page')}] {c['text']}" for c in context]
            try:
                row["judge"] = judge(ollama, judge_model, answer, texts, seed)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                row["judge"] = {"error": f"{type(exc).__name__}"}
            row["judge_context"] = texts
        rows.append(row)
        print(f"  {q['id']:<6} {outcome or '-':<10} {seconds:>6.1f}s  {q['question'][:60]}", flush=True)
    answerable = [r for r in rows if "keyword_correct" in r]
    unanswerable = [r for r in rows if "abstention_correct" in r]
    judged = [r for r in rows if r.get("judge", {}).get("supported") is not None]
    cites = sum(len(r["citations"]) for r in rows)
    seconds = [r["seconds"] for r in rows]
    return {"summary": {
        "questions": len(rows),
        "faithfulness": mean([1.0 if r["judge"]["supported"] else 0.0 for r in judged]),
        "faithfulness_judged": len(judged), "judge_model": judge_model,
        "abstention_correctness": mean([1.0 if r["abstention_correct"] else 0.0 for r in unanswerable]),
        "unanswerable": len(unanswerable),
        "citation_validity": round(sum(r["valid_citations"] for r in rows) / cites, 4) if cites else None,
        "citations": cites,
        "answered_rate": mean([1.0 if r["answered"] else 0.0 for r in answerable]),
        "keyword_correctness": mean([1.0 if r["keyword_correct"] else 0.0 for r in answerable]),
        "fallback_rate": mean([1.0 if r["outcome"] == "fallback" else 0.0 for r in rows]),
        "false_abstention_rate": mean([1.0 if r["outcome"] == "abstained" else 0.0 for r in answerable]),
        "latency_s": {"p50": pct(seconds, .5), "p95": pct(seconds, .95), "max": max(seconds) if seconds else None},
    }, "per_question": rows}


# -- report ------------------------------------------------------------------------------
def markdown(result: dict) -> str:
    m, c, n, e = result["module"], result["component"]["summary"], result["noise"], result["end_to_end"]
    lines = [f"# Evaluation run {result['run_id']} ({result['label']})", "",
             f"API {result['api']} | index {result['index'].get('collection')} generation "
             f"{result['index'].get('generation')} | golden {result['golden']['questions']} questions "
             f"(sha256 {result['golden']['sha256'][:12]}) | seed {result['seed']}", "",
             "| Level | Metric | Value |", "| --- | --- | --- |"]
    if m:
        lines += [f"| module | paraphrase mean cosine ({m['paraphrase_pairs']} pairs) | {m['paraphrase_mean_cosine']} |",
                  f"| module | unrelated mean cosine ({m['unrelated_pairs']} pairs) | {m['unrelated_mean_cosine']} |",
                  f"| module | gap | {m['gap']} |",
                  f"| module | in-domain unrelated mean cosine / gap | {m['in_domain_unrelated_mean_cosine']} / {m['in_domain_gap']} |",
                  f"| module | embedding ms per chunk (mean / p95, n={m['embed_ms_per_chunk']['n']}) | "
                  f"{m['embed_ms_per_chunk']['mean']} / {m['embed_ms_per_chunk']['p95']} |",
                  f"| module | determinism: max abs difference (same text twice) | {m['determinism']['max_abs_component_difference']} |"]
    for metric in ("recall@3", "recall@5", "mrr", "ndcg@5"):
        lines.append(f"| component | {metric} ({c['questions_scored']} q) | {c[metric]} |")
    for metric in ("recall@3", "recall@5", "mrr", "ndcg@5"):
        lines.append(f"| component (typo noise) | {metric} (change) | {n[metric]} ({n['change'].get(metric):+}) |")
    if e:
        s = e["summary"]
        lines += [f"| end-to-end | faithfulness (judge {s['judge_model']}, n={s['faithfulness_judged']}) | {s['faithfulness']} |",
                  f"| end-to-end | abstention correctness (n={s['unanswerable']}) | {s['abstention_correctness']} |",
                  f"| end-to-end | citation validity (n={s['citations']}) | {s['citation_validity']} |",
                  f"| end-to-end | latency p50 / p95 (s) | {s['latency_s']['p50']} / {s['latency_s']['p95']} |",
                  f"| end-to-end | answered rate (answerable) | {s['answered_rate']} |",
                  f"| end-to-end | expected-keyword correctness | {s['keyword_correctness']} |",
                  f"| end-to-end | fallback rate | {s['fallback_rate']} |",
                  f"| end-to-end | false abstention rate | {s['false_abstention_rate']} |"]
    lines += ["", "Recall by category: " + json.dumps(c["by_category"]),
              "Recall by hard kind: " + json.dumps(c["by_hard_kind"]), ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://localhost:8001")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--embed-model", help="default: the model the API under test serves")
    parser.add_argument("--judge-model", default="llama3.2:3b")
    parser.add_argument("--golden", type=Path, default=HERE / "golden.jsonl")
    parser.add_argument("--pairs", type=Path, default=HERE / "embedding_pairs.jsonl")
    parser.add_argument("--label", default="run")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=Path, default=HERE / "results")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--skip-e2e", action="store_true", help="module and component levels only")
    parser.add_argument("--skip-judge", action="store_true")
    parser.add_argument("--only", help="comma-separated question ids (debugging)")
    args = parser.parse_args()
    questions = load_jsonl(args.golden)
    if args.only:
        questions = [q for q in questions if q["id"] in set(args.only.split(","))]
    import hashlib

    golden_sha = hashlib.sha256(args.golden.read_bytes()).hexdigest()
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    client = httpx.Client(base_url=args.api, timeout=args.timeout, trust_env=False)
    print(f"run {run} ({args.label}): {len(questions)} golden questions against {args.api}", flush=True)
    started = time.perf_counter()
    probe = client.post("/api/retrieve", json={"question": "probe", "k": 1}).json()
    index = {"collection": probe.get("collection"), "generation": probe.get("generation"),
             "embed_model": probe.get("embed_model")}
    embed_model = args.embed_model or probe.get("embed_model") or "nomic-embed-text"
    print("component level (retrieval) ...", flush=True)
    component, noise, texts = component_level(client, questions, args.seed)
    print("module level (embedding) ...", flush=True)
    module = module_level(Embedder(args.ollama, embed_model), load_jsonl(args.pairs), texts[:30])
    e2e = None
    if not args.skip_e2e:
        print("end-to-end level (answers) ...", flush=True)
        ollama = None if args.skip_judge else httpx.Client(base_url=args.ollama, timeout=args.timeout,
                                                          trust_env=False)
        e2e = end_to_end(client, ollama, questions, run, args.judge_model, args.seed, args.timeout)
    result = {"run_id": run, "label": args.label, "api": args.api, "seed": args.seed, "index": index,
              "golden": {"file": args.golden.name, "sha256": golden_sha, "questions": len(questions),
                         "ids": [q["id"] for q in questions]},
              "module": module, "component": component, "noise": noise, "end_to_end": e2e,
              "seconds": round(time.perf_counter() - started, 1)}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.out_dir / f"{run}-{args.label}"
    stem.with_suffix(".json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    table = markdown(result)
    stem.with_suffix(".md").write_text(table, encoding="utf-8")
    if e2e:
        sheet = [{"id": r["id"], "trace_id": r["trace_id"], "question": r["question"], "answer": r["answer"],
                  "judge_supported": r["judge"].get("supported"), "context": r["judge_context"], "human_supported": None}
                 for r in e2e["per_question"] if "judge" in r]
        Path(str(stem) + "-judge-sheet.jsonl").write_text(
            "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in sheet), encoding="utf-8")
    print("\n" + table)
    print(f"written {stem.with_suffix('.json')} ({result['seconds']} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
