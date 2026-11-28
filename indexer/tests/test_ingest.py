"""Part A: verification stage and incremental updates, without Chroma, Redis or a model."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from pipeline.config import get_settings
from pipeline.incremental import counts_by_doc
from pipeline.ingest import Ingestor, discover_inbox, markdown
from pipeline.lake import Lake, version_key

DIM = 64


class Collection:
    def __init__(self):
        self.rows: dict[str, tuple[str, list[float], dict]] = {}

    def upsert(self, ids, documents, embeddings, metadatas):
        self.rows.update({i: (d, e, m) for i, d, e, m in zip(ids, documents, embeddings, metadatas)})

    def _match(self, where):
        return [i for i, (_, _, m) in self.rows.items()
                if not where or all(m.get(k) == v for k, v in where.items())]

    def get(self, where=None, include=None, limit=None, offset=0):
        ids = self._match(where)[offset:offset + limit if limit else None]
        return {"ids": ids, "metadatas": [dict(self.rows[i][2]) for i in ids]}

    def delete(self, ids):
        for i in ids:
            self.rows.pop(i, None)

    def update(self, ids, metadatas):
        for i, meta in zip(ids, metadatas):
            text, vector, _ = self.rows[i]
            self.rows[i] = (text, vector, meta)

    def count(self):
        return len(self.rows)


def bag_of_words(texts, settings):
    vectors = []
    for text in texts:
        vector = [0.0] * 1024
        for word in re.findall(r"[a-z]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1.0
        vector[0] += 0.001
        vectors.append(vector)
    return vectors


def write(folder: Path, name: str, body: str, **meta) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    head = "".join(f"{k}: {v}\n" for k, v in meta.items())
    path = folder / name
    path.write_text(f"---\n{head}---\n{body}", encoding="utf-8")
    return path


def doc(folder, name, doc_id, version, body):
    return write(folder, name, body, title=doc_id.replace("-", " ").title(),
                 source=f"https://example.test/{name}", doc_version=version, doc_id=doc_id)


SUFFIXES = ("alpha", "bravo", "delta", "echo", "golf", "hotel", "india", "kilo", "lima",
            "mike", "oscar", "papa", "romeo", "sierra", "tango", "uniform", "victor")


def text(topic: str, repeat: int = 6) -> str:
    """Topic-specific vocabulary, so different topics are far apart for bag_of_words."""
    sentence = " ".join(topic.lower() + s for s in SUFFIXES) + ". "
    return f"# {topic}\n\n" + " ".join(f"{topic} rule {i}. {sentence}" for i in range(repeat))


@pytest.fixture
def make(tmp_path):
    settings = replace(get_settings(), embed_dimension=1024, lake_dir=str(tmp_path / "lake"),
                       ocr_enabled=False, chunk_size=120, chunk_overlap=10,
                       near_duplicate_threshold=0.97)
    collection = Collection()

    def factory():
        return Ingestor(settings, Lake(settings.lake_dir), collection, None, bag_of_words, "run")

    return factory, collection, tmp_path


def run(factory, inbox):
    ingestor = factory()
    ingestor.ingest(str(inbox), lambda: None)
    ingestor.save()
    return ingestor


def test_rerun_on_unchanged_corpus_embeds_zero_chunks(make):
    factory, collection, tmp = make
    inbox = tmp / "a"
    doc(inbox, "fees.md", "fees", "2026", text("Fees"))
    doc(inbox, "hostel.md", "hostel", "2026", text("Hostel"))
    first = run(factory, inbox)
    assert first.stats["accepted"] == 2 and first.stats["chunks_embedded"] > 0
    second = run(factory, inbox)
    assert second.stats["chunks_embedded"] == 0 and second.stats["unchanged"] == 2
    assert not second.changed and second.audit()["orphans"] == []


def test_changed_document_replaces_only_its_own_chunks(make):
    factory, collection, tmp = make
    inbox = tmp / "a"
    doc(inbox, "fees.md", "fees", "2026", text("Fees"))
    doc(inbox, "hostel.md", "hostel", "2026", text("Hostel"))
    run(factory, inbox)
    hostel_ids = set(collection.get({"doc_key": "hostel@2026"})["ids"])
    doc(inbox, "fees.md", "fees", "2026", text("Fees", repeat=8))
    changed = run(factory, inbox)
    assert changed.stats["replaced"] == 1 and changed.stats["unchanged"] == 1
    assert set(collection.get({"doc_key": "hostel@2026"})["ids"]) == hostel_ids
    assert changed.audit()["mismatched"] == [] and changed.audit()["orphans"] == []


def test_deleted_document_leaves_no_orphans(make):
    factory, collection, tmp = make
    inbox = tmp / "a"
    doc(inbox, "fees.md", "fees", "2026", text("Fees"))
    doc(inbox, "hostel.md", "hostel", "2026", text("Hostel"))
    run(factory, inbox)
    ingestor = factory()
    ingestor.delete("fees")
    assert "fees@2026" not in counts_by_doc(collection)
    assert ingestor.audit()["orphans"] == [] and "fees@2026" not in ingestor.docs


def test_newer_version_archives_old_and_restore_rolls_back(make):
    factory, collection, tmp = make
    doc(tmp / "a", "rules-2023.md", "rules", "2023-08", text("Rules"))
    run(factory, tmp / "a")
    doc(tmp / "b", "rules-2026.md", "rules", "2026-06", text("Rules", repeat=7) + " New probation limit.")
    newer = run(factory, tmp / "b")
    assert newer.docs["rules@2023-08"]["status"] == "archived"
    assert newer.stats["chunks_embedded"] > 0 and newer.stats["superseded_now"] == 1
    old = collection.get({"doc_key": "rules@2023-08"})["metadatas"]
    assert old and all(m["superseded"] is True and m["status"] == "archived" for m in old)
    assert (Path(newer.lake.root) / newer.docs["rules@2023-08"]["path"]).exists()
    before = collection.count()
    ingestor = factory()
    ingestor.restore("rules@2023-08")
    assert ingestor.docs["rules@2023-08"]["status"] == "active"
    assert ingestor.docs["rules@2026-06"]["status"] == "archived"
    assert collection.count() == before and ingestor.stats["chunks_embedded"] == 0
    assert all(m["superseded"] is False for m in collection.get({"doc_key": "rules@2023-08"})["metadatas"])


def test_older_version_arriving_later_is_archived_not_quarantined(make):
    factory, collection, tmp = make
    doc(tmp / "a", "rules-2026.md", "rules", "2026-06", text("Rules"))
    run(factory, tmp / "a")
    doc(tmp / "b", "rules-2023.md", "rules", "2023-08", text("Rules", repeat=5) + " Old limit.")
    later = run(factory, tmp / "b")
    row = later.rows[0]
    assert row["action"] == "archive" and not row["checks"]["recency"]["passed"]
    assert later.docs["rules@2023-08"]["status"] == "archived"


def test_planted_problems_are_quarantined_with_reasons(make):
    factory, collection, tmp = make
    inbox = tmp / "a"
    original = doc(inbox, "fees.md", "fees", "2026", text("Fees"))
    run(factory, inbox)
    batch = tmp / "b"
    batch.mkdir()
    (batch / "fees-copy.md").write_bytes(original.read_bytes())                    # exact duplicate
    doc(batch, "fees-edited.md", "fee-notice", "2026",
        text("Fees").replace("rule 3.", "rule three."))                          # near-duplicate
    write(batch, "no-meta.md", text("Library"))                                   # missing metadata
    doc(batch, "empty.md", "empty", "2026", "Draft.")                             # empty
    doc(batch, "garbled.md", "garbled", "2026", "Ã©Ã¨â€™ xqzt bcdfg " * 80)       # garbled
    (batch / "cut.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Catalog >>\n")  # truncated
    doc(batch, "clean.md", "transport", "2026", text("Transport"))                # clean
    result = run(factory, batch)
    by_file = {row["file"]: row for row in result.rows}
    failed = {name: [c for c, v in row["checks"].items() if not v["passed"]]
              for name, row in by_file.items()}
    assert failed["fees-copy.md"] == ["uniqueness"]
    assert "exact duplicate" in by_file["fees-copy.md"]["checks"]["uniqueness"]["reason"]
    assert failed["fees-edited.md"] == ["uniqueness"]
    assert "near-duplicate" in by_file["fees-edited.md"]["checks"]["uniqueness"]["reason"]
    assert failed["no-meta.md"] == ["completeness"]
    assert "missing metadata" in by_file["no-meta.md"]["checks"]["completeness"]["reason"]
    assert "quality" in failed["empty.md"] and "quality" in failed["garbled.md"]
    assert {"quality", "completeness"} <= set(failed["cut.pdf"])
    assert "truncated" in by_file["cut.pdf"]["checks"]["completeness"]["reason"]
    assert failed["clean.md"] == [] and by_file["clean.md"]["action"] == "accept"
    assert result.stats["quarantined"] == 6
    quarantined = list((Path(result.lake.root) / "quarantine" / "run").glob("*.reason.json"))
    assert len(quarantined) == 6
    assert set(counts_by_doc(collection)) == {"fees@2026", "transport@2026"}
    again = run(factory, batch)
    assert again.stats["previously_quarantined"] == 6 and again.stats["chunks_embedded"] == 0
    report = {"run_id": "run", "operation": "test", "collection": "c", "embed_model": "m",
              "chunk_size": 1, "chunk_overlap": 0, "generation": None, "stats": result.stats,
              "verification": result.rows, "events": result.events, "audit": result.audit()}
    assert "**FAIL**: exact duplicate" in markdown(report)


def test_discover_inbox_keeps_files_without_metadata(tmp_path):
    (tmp_path / "_index.json").write_text(json.dumps([{"file": "a.html", "name": "A"}]))
    (tmp_path / "a.html").write_text("<p>a</p>")
    (tmp_path / "b.md").write_text("no front matter")
    (tmp_path / "README.md").write_text("ignored")
    found = {p.name: meta for p, meta in discover_inbox(tmp_path)}
    assert found == {"a.html": {"file": "a.html", "name": "A"}, "b.md": {}}


def test_version_ordering():
    assert version_key("2023-08") < version_key("2026-06")
    assert version_key("snapshot-2026-11-04") < version_key("snapshot-2026-12-01")
