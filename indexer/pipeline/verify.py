"""Stage 1b: Verify. Four checks per document, before chunking (paper 4.2.1).

    python -m pipeline.verify --inbox DIR [--lake DIR] [--report FILE]

This module only judges documents. pipeline/ingest.py moves them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .config import get_settings

MIN_CHARS = 200           # fewer extracted characters than this counts as empty
MIN_LETTER_RATIO = 0.5    # letters / visible characters; lower means garbled
NEAR_DUP_COSINE = 0.97    # document-vector similarity that flags a near-duplicate
SAMPLE_CHARS = 1200
REQUIRED_META = ("source", "title", "doc_version")
CHECKS = ("quality", "completeness", "recency", "uniqueness")
SUFFIXES = {".pdf", ".md", ".html", ".htm", ".txt"}


@dataclass
class Check:
    name: str
    passed: bool
    reason: str


@dataclass
class DocResult:
    file: str
    doc_id: str
    doc_version: str
    sha256: str
    pages: int = 0
    checks: list[Check] = field(default_factory=list)
    supersedes: str | None = None

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def as_dict(self) -> dict:
        return {
            "file": self.file, "doc_id": self.doc_id, "doc_version": self.doc_version,
            "sha256": self.sha256, "pages": self.pages, "passed": self.passed,
            "supersedes": self.supersedes,
            "checks": {c.name: {"passed": c.passed, "reason": c.reason} for c in self.checks},
        }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version)) or (0,)


def load_meta(path: Path) -> dict:
    """Metadata from <file>.meta.json, else from the _index.json beside the file."""
    side = path.with_name(path.name + ".meta.json")
    try:
        if side.exists():
            return json.loads(side.read_text(encoding="utf-8"))
        index = path.with_name("_index.json")
        if index.exists():
            for entry in json.loads(index.read_text(encoding="utf-8")):
                if entry.get("file") == path.name:
                    return {"source": entry.get("url"), "title": entry.get("name"),
                            "doc_version": entry.get("doc_version")}
    except ValueError as exc:
        return {"_meta_error": str(exc)[:100]}
    return {}


def check_quality(text: str, error: str | None) -> Check:
    if error:
        return Check("quality", False, f"extraction failed: {error}")
    stripped = text.strip()
    if len(stripped) < MIN_CHARS:
        return Check("quality", False, f"empty or near-empty text ({len(stripped)} chars)")
    visible = sum(not c.isspace() for c in stripped) or 1
    ratio = sum(c.isalpha() for c in stripped) / visible
    bad = stripped.count("\ufffd") / len(stripped)
    if ratio < MIN_LETTER_RATIO or bad > 0.01:
        return Check("quality", False,
                     f"garbled text (letters {ratio:.2f}, replacement chars {bad:.3f})")
    return Check("quality", True, f"{len(stripped)} chars, letter ratio {ratio:.2f}")


def check_completeness(meta: dict, pages: int, text: str, path: Path, sha: str) -> Check:
    problems = []
    if "_meta_error" in meta:
        problems.append(f"metadata file unreadable ({meta['_meta_error']})")
    missing = [k for k in REQUIRED_META if not str(meta.get(k) or "").strip()]
    if missing:
        problems.append("missing metadata: " + ", ".join(missing))
    if pages < 1:
        problems.append("page count is 0")
    if meta.get("expected_pages") and pages < int(meta["expected_pages"]):
        problems.append(f"truncated: {pages} of {meta['expected_pages']} pages")
    if meta.get("expected_sha256") and meta["expected_sha256"] != sha:
        problems.append("truncated or altered: sha256 differs from the published hash")
    body = text.rstrip()
    if path.suffix.lower() in {".md", ".txt"} and body and body[-1] not in ".!?)\"'|":
        problems.append("text ends mid-sentence (likely truncated)")
    if problems:
        return Check("completeness", False, "; ".join(problems))
    return Check("completeness", True, f"metadata complete, {pages} page(s)")


def check_recency(doc_id: str, version: str, sha: str, known: list[dict]):
    same = [k for k in known if k["doc_id"] == doc_id and k["sha256"] != sha
            and not k.get("superseded")]
    if not same:
        return Check("recency", True, "no earlier version of this document"), None
    newest = max(same, key=lambda k: version_key(k["doc_version"]))
    if version_key(version) >= version_key(newest["doc_version"]):
        return (Check("recency", True, f"newer than {newest['file']} "
                      f"({newest['doc_version']}); the old version will be archived"),
                newest["file"])
    return (Check("recency", False, f"stale: the lake already holds {newest['file']} "
                  f"at version {newest['doc_version']}"), None)


def check_uniqueness(doc_id: str, sha: str, vector, known: list[dict]) -> Check:
    for k in known:
        if k["sha256"] == sha:
            return Check("uniqueness", False, f"exact duplicate of {k['file']} (same sha256)")
    if vector is None:
        return Check("uniqueness", True, "unique by hash (no text to compare)")
    best, best_file = 0.0, None
    for k in known:
        if k["doc_id"] == doc_id or k.get("vector") is None:
            continue
        cosine = sum(a * b for a, b in zip(vector, k["vector"]))
        if cosine > best:
            best, best_file = cosine, k["file"]
    if best >= NEAR_DUP_COSINE:
        return Check("uniqueness", False,
                     f"near-duplicate of {best_file} (cosine {best:.3f} >= {NEAR_DUP_COSINE})")
    return Check("uniqueness", True, f"unique (closest: {best_file or '-'} at {best:.3f})")


def doc_vector(text: str, settings, embed_fn) -> list[float]:
    """One vector per document: the mean of embeddings of its start, middle and end."""
    flat = " ".join(text.split())
    mid = max(0, len(flat) // 2 - SAMPLE_CHARS // 2)
    samples = [flat[:SAMPLE_CHARS], flat[mid:mid + SAMPLE_CHARS], flat[-SAMPLE_CHARS:]]
    vectors = embed_fn([s for s in samples if s.strip()], settings)
    mean = [sum(col) / len(vectors) for col in zip(*vectors)]
    norm = math.hypot(*mean) or 1.0
    return [x / norm for x in mean]


def verify_batch(files, lake_index, lake_vectors, settings, embed_fn=None):
    """Return (results, vectors). A document that fails any check must not be indexed."""
    from .extract import extract

    if embed_fn is None:
        from .embed import embed as embed_fn
    known = [{**e, "doc_id": e.get("doc_id") or Path(e["file"]).stem,
              "vector": lake_vectors.get(e["file"])} for e in lake_index]
    results, vectors = [], {}
    for path in files:
        meta = load_meta(path)
        sha = sha256_file(path)
        doc_id = str(meta.get("doc_id") or path.stem)
        version = str(meta.get("doc_version") or "unknown")
        result = DocResult(path.name, doc_id, version, sha)
        text, error = "", None
        try:
            doc = extract(str(path), version, False, ocr_enabled=settings.ocr_enabled,
                          ocr_cache_dir=settings.ocr_cache_dir)
            result.pages = len(doc.pages)
            text = "\n\n".join(p.text for p in doc.pages)
        except Exception as exc:  # a corrupt file must not stop the batch
            error = f"{type(exc).__name__}: {exc}"[:160]
        recency, supersedes = check_recency(doc_id, version, sha, known)
        exact = any(k["sha256"] == sha for k in known)
        vector = None
        if text.strip() and not exact and not error:
            vector = doc_vector(text, settings, embed_fn)
        result.checks = [
            check_quality(text, error),
            check_completeness(meta, result.pages, text, path, sha),
            recency,
            check_uniqueness(doc_id, sha, vector, known),
        ]
        if result.passed:
            result.supersedes = supersedes
            for k in known:
                if k["file"] == supersedes:
                    k["superseded"] = True
            known.append({"file": path.name, "doc_id": doc_id, "doc_version": version,
                          "sha256": sha, "superseded": False, "vector": vector})
            if vector is not None:
                vectors[path.name] = vector
        results.append(result)
    return results, vectors


def build_report(results: list[DocResult], batch: str) -> dict:
    failed = Counter(c.name for r in results for c in r.checks if not c.passed)
    return {
        "batch": batch, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "documents": len(results), "passed": sum(r.passed for r in results),
        "failed": sum(not r.passed for r in results),
        "failures_by_check": {name: failed.get(name, 0) for name in CHECKS},
        "results": [r.as_dict() for r in results],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify documents (dry run: moves nothing).")
    parser.add_argument("--inbox", required=True)
    parser.add_argument("--lake", help="existing lake dir with _index.json (optional)")
    parser.add_argument("--report")
    args = parser.parse_args()
    inbox = Path(args.inbox)
    files = sorted(p for p in inbox.iterdir() if p.suffix.lower() in SUFFIXES
                   and not p.name.lower().startswith("readme") and not p.name.endswith(".meta.json"))
    lake_index, lake_vectors = [], {}
    if args.lake:
        lake = Path(args.lake)
        if (lake / "_index.json").exists():
            lake_index = json.loads((lake / "_index.json").read_text(encoding="utf-8"))
        vec_file = lake / ".state" / "doc_vectors.json"
        if vec_file.exists():
            lake_vectors = json.loads(vec_file.read_text(encoding="utf-8"))
    results, _ = verify_batch(files, lake_index, lake_vectors, get_settings())
    for r in results:
        print(f"{'PASS' if r.passed else 'FAIL'}  {r.file}")
        for c in r.checks:
            print(f"    {c.name:<13}{'ok  ' if c.passed else 'FAIL'} {c.reason}")
    report = build_report(results, inbox.name)
    print(f"\n{report['passed']} passed, {report['failed']} failed; "
          f"failures by check: {report['failures_by_check']}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
