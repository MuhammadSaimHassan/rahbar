"""RAGOps ingestion Job (Assignment 3, Part A): ingest -> verify -> update data lake ->
update retrieval sources. It is the only writer to the vector store.

    python -m pipeline.ingest --inbox /corpus                 # batch A (image corpus)
    python -m pipeline.ingest --inbox /data/lake/inbox/batch-b
    python -m pipeline.ingest --delete grading-page           # every version of a document
    python -m pipeline.ingest --delete academic-rules-undergrad@2026-06
    python -m pipeline.ingest --restore academic-rules-undergrad@2023-08   # rollback demo
    python -m pipeline.ingest --audit                         # counts by document only

Every run writes reports/<run_id>/ingest-report.{json,md} in the lake, prints the
Markdown report to stdout (kubectl logs), and exits non-zero if the vector store does
not match the manifest (orphan or missing chunks).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .chunk import chunk
from .clean import clean
from .config import IndexerSettings, get_settings
from .extract import extract
from .incremental import (add_chunks, counts_by_doc, delete_doc, open_collection, publish,
                          set_status)
from .lake import Lake, doc_key, file_sha256, run_id
from .run import _front_matter, log
from .verify import (Candidate, check_quality, full_text, normalise_meta, text_digest, verdict_row,
                     verify)

SUPPORTED = {".pdf", ".md", ".html", ".htm", ".txt"}
Embed = Callable[[list[str], IndexerSettings], list[list[float]]]


def discover_inbox(folder: str | Path) -> list[tuple[Path, dict[str, Any]]]:
    """Files in an inbox with whatever metadata came with them. Unlike the A2 discover(),
    nothing is rejected here: missing or wrong metadata is the verification stage's job."""
    root = Path(folder).resolve()
    listed: dict[str, dict[str, Any]] = {}
    index = root / "_index.json"
    if index.exists():
        for entry in json.loads(index.read_text(encoding="utf-8")):
            path = (root / entry["file"]).resolve()
            if path.is_relative_to(root):
                listed[path.name] = entry
    found = []
    for path in sorted(root.iterdir()):
        if (not path.is_file() or path.suffix.lower() not in SUPPORTED
                or path.name.lower().startswith("readme")):
            continue
        meta = listed.get(path.name)
        if meta is None:
            meta = _front_matter(path) if path.suffix.lower() == ".md" else {}
        found.append((path, dict(meta)))
    return found


def document_vector(text: str, settings: IndexerSettings, embed_fn: Embed) -> list[float]:
    """One vector per document for near-duplicate detection: the mean of three
    windows (start, middle, end) so a copy with a few edits still scores close."""
    width = 1500
    middle = max(0, len(text) // 2 - width // 2)
    windows = [w for w in (text[:width], text[middle:middle + width], text[-width:]) if w.strip()]
    vectors = embed_fn(windows, settings)
    mean = [sum(column) / len(vectors) for column in zip(*vectors)]
    norm = sum(x * x for x in mean) ** 0.5 or 1.0
    return [round(x / norm, 6) for x in mean]


class Ingestor:
    def __init__(self, settings: IndexerSettings, lake: Lake, collection: Any, connection: Any,
                 embed_fn: Embed, run: str) -> None:
        self.settings, self.lake, self.collection = settings, lake, collection
        self.connection, self.embed_fn, self.run = connection, embed_fn, run
        self.manifest = lake.load()
        self.docs: dict[str, dict] = self.manifest["documents"]
        self.rows: list[dict[str, Any]] = []
        self.events: list[str] = []
        self.stats = {"files_seen": 0, "unchanged": 0, "accepted": 0, "archived": 0,
                      "quarantined": 0, "previously_quarantined": 0, "replaced": 0,
                      "superseded_now": 0, "deleted_documents": 0, "restored": 0,
                      "chunks_embedded": 0, "chunks_deleted": 0, "chunks_status_changed": 0}
        self.changed = False

    def save(self) -> None:
        self.lake.save(self.manifest)

    # -- ingestion ----------------------------------------------------------------
    def ingest(self, inbox: str, heartbeat: Callable[[], None]) -> None:
        for path, raw in discover_inbox(inbox):
            self.stats["files_seen"] += 1
            meta = normalise_meta(raw, path)
            sha = file_sha256(path)
            key = doc_key(meta["doc_id"], meta["doc_version"] or "unversioned")
            existing = self.docs.get(key)
            # Unchanged = the same file (name and bytes) as the recorded version. A renamed
            # copy claiming the same identity is verified, and fails uniqueness.
            if existing and existing["sha256"] == sha and existing["file"] == path.name:
                self.stats["unchanged"] += 1
                self.rows.append({"file": path.name, "doc_key": key, "action": "unchanged",
                                  "checks": {}, "status": existing["status"]})
                continue
            if sha in self.manifest["quarantine"]:
                earlier = self.manifest["quarantine"][sha]
                self.stats["previously_quarantined"] += 1
                self.rows.append({"file": path.name, "doc_key": key,
                                  "action": "unchanged (quarantined earlier)",
                                  "checks": earlier["checks"]})
                continue
            self.process(path, meta, sha)
            self.save()
            heartbeat()

    def process(self, path: Path, meta: dict[str, Any], sha: str) -> None:
        settings = self.settings
        candidate = Candidate(path, meta, sha)
        log("verifying", file=path.name, doc_key=candidate.key)
        try:
            extracted = extract(str(path), candidate.version, False,
                                ocr_enabled=settings.ocr_enabled,
                                ocr_cache_dir=str(self.lake.root / "ocr-cache"))
            candidate.document = clean(extracted)
        except Exception as exc:  # corrupt or truncated files land here
            candidate.error = f"{type(exc).__name__}: {str(exc)[:160]}"
        text = full_text(candidate.document)
        candidate.text_sha256 = text_digest(text) if text.strip() else None
        if check_quality(candidate).passed:
            candidate.vector = document_vector(text, settings, self.embed_fn)
        verdict = verify(candidate, self.docs, settings.near_duplicate_threshold)
        row = verdict_row(candidate, verdict)
        self.rows.append(row)
        log("verified", file=path.name, action=verdict.action,
            failed=[c.name for c in verdict.checks if not c.passed])
        if verdict.action == "quarantine":
            row["lake_path"] = self.lake.quarantine(self.run, path, row)
            self.manifest["quarantine"][sha] = {"file": path.name, "doc_key": candidate.key,
                                                "run": self.run, "checks": row["checks"]}
            self.stats["quarantined"] += 1
            return
        assert candidate.document is not None
        status = "active" if verdict.action == "accept" else "archived"
        pieces = chunk(candidate.document, settings.chunk_size, settings.chunk_overlap)
        if not pieces:
            raise ValueError(f"{path.name} passed verification but produced no chunks")
        vectors = self.embed_fn([p.text for p in pieces], settings)
        self.stats["chunks_embedded"] += len(pieces)
        if verdict.replaces:
            old = self.docs.pop(verdict.replaces)
            self.stats["chunks_deleted"] += delete_doc(self.collection, verdict.replaces)
            self.lake.retire(self.run, old["path"])
            self.stats["replaced"] += 1
            self.events.append(f"replaced changed content of {verdict.replaces}")
        record = {
            "key": candidate.key, "doc_id": candidate.doc_id, "version": candidate.version,
            "title": meta.get("title"), "source": meta.get("source"), "file": path.name,
            "sha256": sha, "text_sha256": candidate.text_sha256,
            "pages": len(candidate.document.pages), "status": status,
            "chunk_ids": [p.id for p in pieces], "vector": candidate.vector,
            "synthetic": meta.get("synthetic", False), "ingested_run": self.run,
        }
        record["path"] = self.lake.place("docs" if status == "active" else "archive",
                                         candidate.doc_id, candidate.version, path)
        add_chunks(self.collection, pieces, vectors, record, settings)
        self.docs[candidate.key] = record
        self.stats["accepted" if status == "active" else "archived"] += 1
        for older in verdict.supersedes:
            self.archive(older, f"superseded by {candidate.key}")
        self.changed = True

    def archive(self, key: str, why: str) -> None:
        record = self.docs[key]
        self.stats["chunks_status_changed"] += set_status(self.collection, key, "archived")
        record["status"] = "archived"
        record["path"] = self.lake.move(record["path"], "archive", record["doc_id"], record["version"])
        self.stats["superseded_now"] += 1
        self.events.append(f"archived {key}: {why}")
        self.changed = True

    # -- explicit operations ------------------------------------------------------
    def delete(self, target: str) -> None:
        keys = [target] if "@" in target else [k for k, r in self.docs.items() if r["doc_id"] == target]
        if not keys or any(k not in self.docs for k in keys):
            raise ValueError(f"no document {target} in the manifest")
        for key in keys:
            before = len(self.collection.get(where={"doc_key": key}, include=[])["ids"])
            removed = delete_doc(self.collection, key)
            record = self.docs.pop(key)
            self.lake.retire(self.run, record["path"])
            self.stats["chunks_deleted"] += removed
            self.stats["deleted_documents"] += 1
            self.events.append(f"deleted {key}: {before} chunks before, 0 after")
        self.changed = True
        self.save()

    def restore(self, key: str) -> None:
        record = self.docs.get(key)
        if record is None or record["status"] != "archived":
            raise ValueError(f"{key} is not an archived version in the manifest")
        for other, rec in self.docs.items():
            if rec["doc_id"] == record["doc_id"] and rec["status"] == "active":
                self.archive(other, f"rolled back to {key}")
        self.stats["chunks_status_changed"] += set_status(self.collection, key, "active")
        record["status"] = "active"
        record["path"] = self.lake.move(record["path"], "docs", record["doc_id"], record["version"])
        self.stats["restored"] += 1
        self.events.append(f"restored {key} to active (no re-embedding)")
        self.changed = True
        self.save()

    # -- audit and report ---------------------------------------------------------
    def audit(self) -> dict[str, Any]:
        stored = counts_by_doc(self.collection)
        rows, orphans, mismatched = [], [], []
        for key in sorted(set(stored) | set(self.docs)):
            in_store = sum(stored.get(key, {}).values())
            record = self.docs.get(key)
            expected = len(record["chunk_ids"]) if record else 0
            statuses = ",".join(f"{s}={n}" for s, n in stored.get(key, {}).items()) or "-"
            rows.append({"doc_key": key, "manifest_status": record["status"] if record else "not in manifest",
                         "chunks_in_store": in_store, "chunks_in_manifest": expected,
                         "store_status": statuses})
            if record is None and in_store:
                orphans.append(key)
            elif in_store != expected or (record and set(stored.get(key, {})) - {record["status"]}):
                mismatched.append(key)
        return {"documents": rows, "orphans": orphans, "mismatched": mismatched,
                "collection_count": int(self.collection.count())}


def markdown(report: dict[str, Any]) -> str:
    def cell(check: dict | None) -> str:
        if not check:
            return "-"
        return ("PASS" if check["passed"] else "**FAIL**") + ": " + check["reason"].replace("|", "/")

    lines = [f"# Ingestion run {report['run_id']}", "",
             f"- operation: {report['operation']}",
             f"- collection: `{report['collection']}` (embedding `{report['embed_model']}`, "
             f"chunk size {report['chunk_size']}/{report['chunk_overlap']})",
             f"- generation published: {report['generation'] or 'none (no change)'}", "",
             "| Counter | Value |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in report["stats"].items()]
    lines += ["", "## Verification (per document, per check)", "",
              "| File | doc_key | Quality | Completeness | Recency | Uniqueness | Action |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for row in report["verification"]:
        checks = row.get("checks", {})
        lines.append(f"| {row['file']} | {row['doc_key']} | {cell(checks.get('quality'))} | "
                     f"{cell(checks.get('completeness'))} | {cell(checks.get('recency'))} | "
                     f"{cell(checks.get('uniqueness'))} | {row['action']} |")
    if report["events"]:
        lines += ["", "## Lake and index changes", ""] + [f"- {e}" for e in report["events"]]
    audit = report["audit"]
    lines += ["", "## Chunks per document in the vector store (count by doc_key)", "",
              "| doc_key | manifest status | chunks in store (by status) | in store | in manifest |",
              "| --- | --- | --- | --- | --- |"]
    lines += [f"| {r['doc_key']} | {r['manifest_status']} | {r['store_status']} | "
              f"{r['chunks_in_store']} | {r['chunks_in_manifest']} |" for r in audit["documents"]]
    lines += ["", f"Collection count: {audit['collection_count']}. "
              f"Orphan documents: {', '.join(audit['orphans']) or 'none'}. "
              f"Mismatched: {', '.join(audit['mismatched']) or 'none'}.", ""]
    return "\n".join(lines)


def get_clients(settings: IndexerSettings) -> tuple[Any, Any]:
    from .store import get_client, get_redis

    return get_client(settings), get_redis(settings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RAGOps ingestion: verify, update lake and index.")
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--inbox", action="append", help="folder of incoming documents (repeatable)")
    op.add_argument("--delete", help="doc_id (all versions) or doc_id@version")
    op.add_argument("--restore", help="doc_id@version of an archived version to make active")
    op.add_argument("--audit", action="store_true", help="only count chunks by document")
    parser.add_argument("--report-copy", help="also copy the reports into this folder")
    args = parser.parse_args(argv)
    from .embed import embed

    settings = get_settings()
    run = run_id()
    lake = Lake(settings.lake_dir, settings.collection)
    operation = (f"ingest {', '.join(args.inbox)}" if args.inbox else
                 f"delete {args.delete}" if args.delete else
                 f"restore {args.restore}" if args.restore else "audit")
    log("ingestion starting", run=run, operation=operation, collection=settings.collection,
        embed_model=settings.embed_model, lake=settings.lake_dir)
    started = time.perf_counter()
    client, connection = get_clients(settings)
    lock = connection.lock(f"rahbar:index:{settings.collection}:writer",
                           timeout=settings.writer_lock_seconds, blocking_timeout=0)
    if not lock.acquire(blocking=False):
        log("ingestion refused", reason="another writer holds the index lock")
        return 3
    try:
        if args.inbox or args.restore:
            embed(["index compatibility probe"], settings)  # fail fast on a bad pin
        collection = open_collection(client, settings)
        ingestor = Ingestor(settings, lake, collection, connection, embed, run)
        heartbeat = lambda: lock.extend(settings.writer_lock_seconds, replace_ttl=True)  # noqa: E731
        if args.inbox:
            for inbox in args.inbox:
                ingestor.ingest(inbox, heartbeat)
        elif args.delete:
            ingestor.delete(args.delete)
        elif args.restore:
            ingestor.restore(args.restore)
        catalog = connection.get(f"rahbar:index:{settings.collection}:active")
        generation = None
        if ingestor.changed or catalog is None or '"incremental"' not in catalog:
            generation = publish(connection, settings, ingestor.docs, int(collection.count()))
        ingestor.manifest.setdefault("history", []).append(
            {"run": run, "operation": operation, "stats": ingestor.stats, "generation": generation})
        ingestor.save()
        audit = ingestor.audit()
        report = {"run_id": run, "operation": operation, "collection": settings.collection,
                  "embed_model": settings.embed_model, "chunk_size": settings.chunk_size,
                  "chunk_overlap": settings.chunk_overlap,
                  "near_duplicate_threshold": settings.near_duplicate_threshold,
                  "generation": generation, "stats": ingestor.stats,
                  "verification": ingestor.rows, "events": ingestor.events, "audit": audit,
                  "seconds": round(time.perf_counter() - started, 1)}
        folder = lake.report_dir(run)
        (folder / "ingest-report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        text = markdown(report)
        (folder / "ingest-report.md").write_text(text, encoding="utf-8")
        if args.report_copy:
            target = Path(args.report_copy) / f"ingest-{run}"
            shutil.copytree(folder, target, dirs_exist_ok=True)
        print(text, flush=True)
        log("ingestion finished", run=run, seconds=report["seconds"], **ingestor.stats,
            collection_count=audit["collection_count"], orphans=len(audit["orphans"]))
        return 1 if audit["orphans"] or audit["mismatched"] else 0
    except Exception as exc:
        log("ingestion failed", run=run, error_type=type(exc).__name__, error=str(exc))
        return 1
    finally:
        try:
            if lock.owned():
                lock.release()
        finally:
            connection.close()


if __name__ == "__main__":
    sys.exit(main())
