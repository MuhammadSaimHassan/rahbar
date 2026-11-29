"""Verification stage (paper 4.2.2): runs after extraction and before chunking.

Every incoming document gets pass/fail with a reason for four checks:

    quality       empty text, garbled text, or failed extraction
    completeness  required metadata (source, title, date/version, page count); not truncated
    recency       a newer version of the same document (same doc_id) is already in the lake
    uniqueness    exact duplicate (file or text hash) or near-duplicate (embedding cosine)

Decision: a quality, completeness or uniqueness failure quarantines the file (never
indexed). A recency failure alone archives it: the old version is indexed but excluded
from retrieval by metadata, so it can be restored later.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .lake import doc_key, slug, version_key
from .models import Document

MIN_CHARACTERS = 200          # fewer non-space characters than this is "empty"
MIN_CLEAN_CHARACTER_RATIO = 0.90  # letters, digits, whitespace and normal punctuation
MAX_MOJIBAKE_RATIO = 0.002    # U+FFFD and classic UTF-8-as-Latin-1 sequences
MIN_WORDLIKE_RATIO = 0.75     # alphabetic tokens of 4+ letters that contain a vowel
MAX_EMPTY_PAGE_RATIO = 0.5
PDF_TRAILER_WINDOW = 2048

_NORMAL = re.compile(r"[\w\s.,;:!?'\"()\[\]{}\-–—/\\%&@#*+=<>|$€£₨~^`_]", re.UNICODE)
_MOJIBAKE = re.compile(r"�|Ã[\x80-\xbf]|â€|Â[\x80-\xbf ]")


@dataclass
class Check:
    name: str
    passed: bool
    reason: str


@dataclass
class Candidate:
    path: Path
    meta: dict[str, Any]
    sha256: str
    document: Document | None = None
    error: str | None = None
    text_sha256: str | None = None
    vector: list[float] | None = None

    @property
    def doc_id(self) -> str:
        return str(self.meta["doc_id"])

    @property
    def version(self) -> str:
        return str(self.meta.get("doc_version") or "unversioned")

    @property
    def key(self) -> str:
        return doc_key(self.doc_id, self.version)


@dataclass
class Verdict:
    checks: list[Check]
    action: str                                   # accept | archive | quarantine
    supersedes: list[str] = field(default_factory=list)
    replaces: str | None = None                   # same doc_key, changed content

    def as_dict(self) -> dict[str, Any]:
        return {"action": self.action, "supersedes": self.supersedes, "replaces": self.replaces,
                "checks": {c.name: {"passed": c.passed, "reason": c.reason} for c in self.checks}}


def normalise_meta(raw: dict[str, Any], path: Path) -> dict[str, Any]:
    """Map _index.json or front-matter fields onto the names the checks use."""
    title = raw.get("title") or raw.get("name")
    version = raw.get("doc_version") or raw.get("version") or raw.get("date")
    if str(version).strip().lower() in {"", "unknown", "none"}:
        version = None
    return {
        "title": title or None,
        "source": raw.get("url") or raw.get("source") or None,
        "doc_version": str(version) if version else None,
        "doc_id": raw.get("doc_id") or (slug(title) if title else slug(path.stem)),
        "declared_bytes": raw.get("bytes"),
        "declared_sha256": raw.get("sha256"),
        "synthetic": bool(raw.get("synthetic", False)),
    }


def full_text(document: Document | None) -> str:
    return "\n\n".join(page.text for page in document.pages) if document else ""


def text_digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.lower().split()).encode("utf-8")).hexdigest()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.hypot(*a), math.hypot(*b)
    return dot / (na * nb) if na and nb else 0.0


def quality_features(text: str, document: Document | None) -> dict[str, float]:
    visible = [ch for ch in text if not ch.isspace()]
    words = re.findall(r"[A-Za-z]{4,}", text)
    pages = len(document.pages) if document else 0
    empty = sum(not page.text.strip() for page in document.pages) if document else 0
    return {
        "characters": len(visible),
        "clean_ratio": (sum(bool(_NORMAL.match(ch)) for ch in text) / len(text)) if text else 0.0,
        "mojibake_ratio": (len(_MOJIBAKE.findall(text)) / len(text)) if text else 0.0,
        "wordlike_ratio": (sum(bool(re.search(r"[aeiouyAEIOUY]", w)) for w in words) / len(words))
        if words else 0.0,
        "empty_page_ratio": empty / pages if pages else 1.0,
    }


def check_quality(candidate: Candidate) -> Check:
    if candidate.error:
        return Check("quality", False, f"extraction failed: {candidate.error}")
    text = full_text(candidate.document)
    f = quality_features(text, candidate.document)
    if f["characters"] < MIN_CHARACTERS:
        return Check("quality", False, f"empty: {int(f['characters'])} characters of text")
    problems = []
    if f["clean_ratio"] < MIN_CLEAN_CHARACTER_RATIO:
        problems.append(f"only {f['clean_ratio']:.0%} normal characters")
    if f["mojibake_ratio"] > MAX_MOJIBAKE_RATIO:
        problems.append(f"{f['mojibake_ratio']:.2%} encoding-damage sequences")
    if f["wordlike_ratio"] < MIN_WORDLIKE_RATIO:
        problems.append(f"only {f['wordlike_ratio']:.0%} of words look like words")
    if problems:
        return Check("quality", False, "garbled: " + "; ".join(problems))
    if f["empty_page_ratio"] > MAX_EMPTY_PAGE_RATIO:
        return Check("quality", False, f"failed extraction on {f['empty_page_ratio']:.0%} of pages")
    return Check("quality", True,
                 f"{int(f['characters'])} chars, {f['clean_ratio']:.0%} clean, "
                 f"{f['wordlike_ratio']:.0%} word-like")


def check_completeness(candidate: Candidate) -> Check:
    meta = candidate.meta
    missing = [name for name in ("source", "title", "doc_version") if not meta.get(name)]
    if candidate.document is None or not candidate.document.pages:
        missing.append("page count")
    problems = [f"missing metadata: {', '.join(missing)}"] if missing else []
    size = candidate.path.stat().st_size
    declared = meta.get("declared_bytes")
    if isinstance(declared, int) and declared != size:
        problems.append(f"truncated: {size:,} bytes on disk, {declared:,} declared")
    elif meta.get("declared_sha256") and meta["declared_sha256"] != candidate.sha256:
        problems.append("content differs from the declared sha256")
    if candidate.path.suffix.lower() == ".pdf":
        with candidate.path.open("rb") as handle:
            handle.seek(max(0, size - PDF_TRAILER_WINDOW))
            if b"%%EOF" not in handle.read():
                problems.append("truncated: PDF has no %%EOF trailer")
    if problems:
        return Check("completeness", False, "; ".join(problems))
    pages = len(candidate.document.pages) if candidate.document else 0
    return Check("completeness", True, f"source, title, version {candidate.version}, {pages} page(s)")


def check_recency(candidate: Candidate, documents: dict[str, dict]) -> tuple[Check, list[str], str | None]:
    """Compare with other versions of the same doc_id already in the lake."""
    if not candidate.meta.get("doc_version"):
        return Check("recency", True, "not compared: document has no version"), [], None
    same = {key: rec for key, rec in documents.items() if rec["doc_id"] == candidate.doc_id}
    replaces = candidate.key if candidate.key in same else None
    others = {key: rec for key, rec in same.items() if key != candidate.key}
    if not others:
        reason = "same version, changed content" if replaces else f"no other version of {candidate.doc_id}"
        return Check("recency", True, reason), [], replaces
    mine = version_key(candidate.version)
    newer = sorted((k for k, r in others.items() if version_key(r["version"]) > mine),
                   key=lambda k: version_key(others[k]["version"]))
    if newer:
        return Check("recency", False, f"superseded: newer version {newer[-1]} is in the lake"), [], replaces
    older = [k for k, r in others.items() if r["status"] == "active"]
    reason = f"newest version; supersedes {', '.join(older)}" if older else "newest version"
    return Check("recency", True, reason), older, replaces


def check_uniqueness(candidate: Candidate, documents: dict[str, dict], threshold: float) -> Check:
    for key, rec in documents.items():
        if key == candidate.key and rec["file"] == candidate.path.name:
            continue  # the version this file is replacing
        if rec["sha256"] == candidate.sha256:
            return Check("uniqueness", False, f"exact duplicate of {key} (same file sha256)")
        if candidate.text_sha256 and rec.get("text_sha256") == candidate.text_sha256:
            return Check("uniqueness", False, f"exact duplicate of {key} (same extracted text)")
    if candidate.vector is None:
        return Check("uniqueness", True, "no exact duplicate; near-duplicate not evaluated (no usable text)")
    best_key, best = None, -1.0
    for key, rec in documents.items():
        if rec["doc_id"] == candidate.doc_id or not rec.get("vector"):
            continue  # versions of the same document are the recency check's job
        score = cosine(candidate.vector, rec["vector"])
        if score > best:
            best_key, best = key, score
    if best_key and best >= threshold:
        return Check("uniqueness", False,
                     f"near-duplicate of {best_key} (cosine {best:.3f} >= {threshold})")
    closest = f"; closest {best_key} at {best:.3f}" if best_key else ""
    return Check("uniqueness", True, f"no duplicate{closest}")


def verify(candidate: Candidate, documents: dict[str, dict], threshold: float) -> Verdict:
    quality = check_quality(candidate)
    completeness = check_completeness(candidate)
    recency, supersedes, replaces = check_recency(candidate, documents)
    uniqueness = check_uniqueness(candidate, documents, threshold)
    checks = [quality, completeness, recency, uniqueness]
    if not (quality.passed and completeness.passed and uniqueness.passed):
        return Verdict(checks, "quarantine")
    if not recency.passed:
        return Verdict(checks, "archive", [], replaces)
    return Verdict(checks, "accept", supersedes, replaces)


def verdict_row(candidate: Candidate, verdict: Verdict) -> dict[str, Any]:
    return {"file": candidate.path.name, "doc_key": candidate.key, "sha256": candidate.sha256,
            "title": candidate.meta.get("title"), "synthetic": candidate.meta.get("synthetic"),
            **verdict.as_dict(), "checks_list": [asdict(c) for c in verdict.checks]}
