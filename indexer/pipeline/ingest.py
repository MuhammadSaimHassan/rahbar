"""Ingestion Job: verify the inbox, update the data lake, embed only what is new, publish.

    python -m pipeline.ingest --data /data --seed /corpus     # the normal Job
    python -m pipeline.ingest --data /data --delete FILE      # remove a document
    python -m pipeline.ingest --data /data --restore FILE     # bring back an archived version
    python -m pipeline.ingest --data /data --counts           # chunks per source in the live index

Layout under --data: inbox/  lake/ (+ lake/archive/)  quarantine/  state/  reports/  trash/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import sys
import time
from dataclasses import replace
from pathlib import Path

from .config import get_settings
from .run import log, run_pipeline
from .verify import SUFFIXES, build_report, verify_batch


class EmbedCache:
    """Vector cache keyed by sha256(model + text): unchanged chunks are never re-embedded."""

    def __init__(self, path: Path, model: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute("CREATE TABLE IF NOT EXISTS vec (k TEXT PRIMARY KEY, v BLOB)")
        self.model = model
        self.hits = 0
        self.misses = 0

    def _key(self, text: str) -> str:
        return hashlib.sha256((self.model + "\n" + text).encode("utf-8")).hexdigest()

    def __call__(self, texts, settings):
        from .embed import embed

        keys = [self._key(t) for t in texts]
        out: list = [None] * len(texts)
        missing: list[int] = []
        for i, key in enumerate(keys):
            row = self.db.execute("SELECT v FROM vec WHERE k = ?", (key,)).fetchone()
            if row is None:
                missing.append(i)
            else:
                out[i] = list(struct.unpack(f"{len(row[0]) // 4}f", row[0]))
        self.hits += len(texts) - len(missing)
        if missing:
            fresh = embed([texts[i] for i in missing], settings)
            for i, vector in zip(missing, fresh):
                out[i] = vector
                self.db.execute("INSERT OR REPLACE INTO vec VALUES (?, ?)",
                                (keys[i], struct.pack(f"{len(vector)}f", *vector)))
            self.db.commit()
            self.misses += len(missing)
        return out


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def inbox_files(inbox: Path) -> list[Path]:
    return sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES
                  and not p.name.lower().startswith("readme") and not p.name.endswith(".meta.json"))


def entry_meta(path: Path) -> dict:
    side = path.with_name(path.name + ".meta.json")
    if side.exists():
        return json.loads(side.read_text(encoding="utf-8"))
    index = path.with_name("_index.json")
    if index.exists():
        for e in json.loads(index.read_text(encoding="utf-8")):
            if e.get("file") == path.name:
                return e
    return {}


def archive_entry(lake: Path, entry: dict, vectors: dict) -> None:
    if entry["file"].startswith("archive/"):
        return
    src = lake / entry["file"]
    rel = f"archive/{src.stem}__{entry['sha256'][:8]}{src.suffix}"
    (lake / "archive").mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(lake / rel))
    if entry["file"] in vectors:
        vectors[rel] = vectors.pop(entry["file"])
    entry["file"], entry["superseded"] = rel, True


def restore_entry(lake: Path, entry: dict, vectors: dict) -> None:
    dest = entry["orig_file"]
    shutil.move(str(lake / entry["file"]), str(lake / dest))
    if entry["file"] in vectors:
        vectors[dest] = vectors.pop(entry["file"])
    entry["file"], entry["superseded"] = dest, False


def find(entries: list[dict], name: str, archived: bool | None = None) -> dict | None:
    for e in entries:
        is_archived = e["file"].startswith("archive/")
        if archived is not None and is_archived != archived:
            continue
        if name in (e["file"], Path(e["file"]).name, e.get("orig_file")):
            return e
    return None


def counts(settings) -> int:
    from collections import Counter

    from .store import get_client, get_redis

    raw = get_redis(settings).get(f"rahbar:index:{settings.collection}:active")
    if not raw:
        print("no published index")
        return 1
    catalog = json.loads(raw)
    collection = get_client(settings).get_collection(catalog["collection"])
    metas = collection.get(include=["metadatas"])["metadatas"]
    tally = Counter((m["source"], bool(m["superseded"])) for m in metas)
    print(f"collection {catalog['collection']}  total chunks {len(metas)}")
    for (source, sup), n in sorted(tally.items()):
        print(f"  {n:5d}  {source}{'  [superseded]' if sup else ''}")
    return 0


def counts_by_doc(settings, data: str) -> int:
    from collections import Counter

    from .store import get_client, get_redis

    raw = get_redis(settings).get(f"rahbar:index:{settings.collection}:active")
    if not raw:
        print("no published index")
        return 1
    catalog = json.loads(raw)
    entries = load_json(Path(data) / "lake" / "_index.json", [])
    owner = {Path(e["file"]).name: e["doc_id"] for e in entries}
    collection = get_client(settings).get_collection(catalog["collection"])
    metas = collection.get(include=["metadatas"])["metadatas"]
    tally: Counter = Counter()
    for m in metas:
        doc = owner.get(m["source"], "ORPHAN:" + m["source"])
        tally[(doc, "superseded" if m["superseded"] else "active")] += 1
    print(f"collection {catalog['collection']}  total chunks {len(metas)}")
    for (doc, state), n in sorted(tally.items()):
        print(f"  {n:5d}  {doc}  [{state}]")
    print("orphan chunks:", sum(n for (d, _), n in tally.items() if d.startswith("ORPHAN:")))
    return 0


def ingest(args, settings) -> int:
    data = Path(args.data)
    inbox, lake = data / "inbox", data / "lake"
    quarantine, state, reports = data / "quarantine", data / "state", data / "reports"
    for d in (inbox, lake, quarantine, state, reports):
        d.mkdir(parents=True, exist_ok=True)
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    index_path, vec_path = lake / "_index.json", state / "doc_vectors.json"

    if args.seed and not index_path.exists():
        for src in Path(args.seed).iterdir():
            if src.is_file():
                shutil.copy2(src, inbox / src.name)
        log("seeded inbox from corpus", seed=args.seed)

    entries: list[dict] = load_json(index_path, [])
    vectors: dict = load_json(vec_path, {})

    if args.delete:
        target = find(entries, args.delete, archived=False) or find(entries, args.delete)
        if target is None:
            raise ValueError(f"no such document in the lake: {args.delete}")
        (data / "trash").mkdir(parents=True, exist_ok=True)
        for old in [e for e in entries if e["doc_id"] == target["doc_id"]]:
            shutil.move(str(lake / old["file"]), str(data / "trash" / Path(old["file"]).name))
            entries.remove(old)
            vectors.pop(old["file"], None)
        log("deleted document and all its versions", doc_id=target["doc_id"])

    if args.restore:
        target = find(entries, args.restore, archived=True)
        if target is None:
            raise ValueError(f"no archived version named: {args.restore}")
        for current in entries:
            if current["doc_id"] == target["doc_id"] and not current["file"].startswith("archive/"):
                archive_entry(lake, current, vectors)
        restore_entry(lake, target, vectors)
        log("restored archived version", file=args.restore)

    files = inbox_files(inbox)
    results, n_pass, n_fail, n_arch = [], 0, 0, 0
    if files:
        results, new_vectors = verify_batch(files, entries, vectors, settings)
        for r in results:
            path = inbox / r.file
            side = path.with_name(path.name + ".meta.json")
            if r.passed:
                meta = entry_meta(path)
                if r.supersedes:
                    old = find(entries, r.supersedes, archived=False)
                    if old:
                        archive_entry(lake, old, vectors)
                        n_arch += 1
                shutil.move(str(path), str(lake / r.file))
                entries.append({
                    "name": meta.get("title") or meta.get("name") or r.file, "file": r.file,
                    "orig_file": r.file, "doc_id": r.doc_id, "doc_version": r.doc_version,
                    "superseded": bool(meta.get("superseded", False)), "sha256": r.sha256,
                    "source": meta.get("source") or meta.get("url"),
                    "bytes": (lake / r.file).stat().st_size,
                    "ingested_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
                if r.file in new_vectors:
                    vectors[r.file] = new_vectors[r.file]
                if side.exists():
                    side.unlink()
                n_pass += 1
            else:
                qdir = quarantine / run_id
                qdir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(qdir / r.file))
                if side.exists():
                    shutil.move(str(side), str(qdir / side.name))
                save_json(qdir / (r.file + ".reasons.json"), r.as_dict())
                n_fail += 1
        leftover = inbox / "_index.json"
        if leftover.exists():
            leftover.unlink()
    save_json(reports / f"verification-{run_id}.json", build_report(results, run_id))
    save_json(index_path, entries)
    save_json(vec_path, vectors)
    log("verification done", inbox_files=len(files), passed=n_pass, quarantined=n_fail,
        archived=n_arch)

    cache = EmbedCache(state / "embed_cache.sqlite", settings.embed_model)
    total = run_pipeline(replace(settings, corpus_dir=str(lake)), embed_fn=cache,
                         skip_store=args.no_publish,
                         report_path=str(reports / f"index-{run_id}.json"))
    summary = {
        "run_id": run_id, "inbox_files": len(files), "passed": n_pass, "quarantined": n_fail,
        "archived": n_arch, "lake_documents": len(entries), "chunks_total": total,
        "chunks_embedded": cache.misses, "chunks_reused": cache.hits,
        "published": not args.no_publish,
    }
    save_json(reports / f"ingest-{run_id}.json", summary)
    print(json.dumps(summary, indent=2), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify, update the lake, embed new chunks, publish.")
    parser.add_argument("--data", default=os.environ.get("DATA_DIR", "/data"))
    parser.add_argument("--seed", help="corpus dir copied into the inbox when the lake is empty")
    parser.add_argument("--no-publish", action="store_true", help="skip the Chroma/Redis write")
    parser.add_argument("--delete", metavar="FILE")
    parser.add_argument("--restore", metavar="FILE")
    parser.add_argument("--counts", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.counts:
        return counts_by_doc(settings, args.data)
    started = time.perf_counter()
    try:
        code = ingest(args, settings)
    except Exception as exc:
        log("ingest failed", error_type=type(exc).__name__, error=str(exc))
        return 1
    log("ingest finished", seconds=round(time.perf_counter() - started, 1))
    return code


if __name__ == "__main__":
    sys.exit(main())
