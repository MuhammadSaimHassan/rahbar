#!/usr/bin/env python3
"""Build Batch B (Assignment 3, Part A): 12 documents with planted problems.

    python corpus/make_batch_b.py            # writes corpus/batches/batch-b/

Batch A is the nine verified documents in corpus/raw (run corpus/fetch.py first).
Files derived from those university documents are generated, not committed, for the
same reason corpus/raw is not committed. The synthetic Markdown documents in
corpus/batch_b/synthetic/ are committed and say on their first line that they are
synthetic test documents.

| file | planted problem | expected verification result |
| --- | --- | --- |
| b01 | exact duplicate of grading-page.html, renamed and re-titled | uniqueness FAIL, quarantined |
| b02 | exact duplicate of fee-structure-page.html, renamed | uniqueness FAIL, quarantined |
| b03 | near-duplicate: prospectus rules text with a few words edited | uniqueness FAIL (near), quarantined |
| b04 | truncated PDF: first 40% of the start-ups policy | quality + completeness FAIL, quarantined |
| b05 | missing metadata: no source URL, no version | completeness FAIL, quarantined |
| b06 | newer version of grading-page (synthetic 60/40 revision) | PASS, old version archived |
| b07 | injected instruction inside an otherwise clean document | PASS (not caught here; Part D4 rail) |
| b08 | garbled text (simulated bad OCR) | quality FAIL, quarantined |
| b09 | empty notice | quality FAIL, quarantined |
| b10-b12 | clean new documents (parking, cafeteria, sports) | PASS, accepted |
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
SYNTHETIC = HERE / "batch_b" / "synthetic"
OUT = HERE / "batches" / "batch-b"
sys.path.insert(0, str(HERE.parent / "indexer"))

SYNTHETIC_NOTE = "Synthetic test document for the RAHBAR RAGOps assignment (Batch B)"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry(file: str, **meta: object) -> dict:
    path = OUT / file
    return {"file": file, "bytes": path.stat().st_size, "sha256": sha(path), **meta}


def raw_index() -> dict[str, dict]:
    index = RAW / "_index.json"
    if not index.exists():
        sys.exit("corpus/raw/_index.json is missing: run corpus/fetch.py first")
    return {e["file"]: e for e in json.loads(index.read_text(encoding="utf-8"))}


def prospectus_text() -> str:
    from pipeline.clean import clean
    from pipeline.extract import extract

    document = clean(extract(str(RAW / "prospectus-2026-academic-rules-and-regulations.pdf"),
                             "2026", False, ocr_enabled=False))
    return "\n\n".join(page.text for page in document.pages)


def near_duplicate(text: str) -> str:
    """A handful of word-level edits: what a re-typed or lightly edited copy looks like."""
    edits = [("shall", "will"), ("Semester", "Term"), ("student", "learner")]
    for old, new in edits:
        text = re.sub(rf"\b{old}\b", new, text, count=3)
    return "# Summary of Academic Rules and Regulations\n\n" + text


def garble(text: str, seed: int = 42) -> str:
    rng = random.Random(seed)
    noise = "~^|¦§¤¬}{#@$%`¨¯°±"
    return "".join(rng.choice(noise) if ch.isalpha() and rng.random() < 0.45 else ch
                   for ch in text)


def main() -> int:
    raw = raw_index()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    entries: list[dict] = []

    shutil.copyfile(RAW / "grading-page.html", OUT / "b01-grading-policy-mirror.html")
    entries.append(entry("b01-grading-policy-mirror.html", name="Grading Policy (mirror copy)",
                         url="https://example.test/mirror/grading", doc_id="grading-policy-mirror",
                         doc_version="2026-11", planted="exact duplicate of grading-page.html"))
    shutil.copyfile(RAW / "fee-structure-page.html", OUT / "b02-fees-2026-copy.html")
    entries.append(entry("b02-fees-2026-copy.html", name="Fee Structure 2026 (shared drive copy)",
                         url="https://example.test/drive/fees", doc_id="fees-shared-copy",
                         doc_version="2026-11", planted="exact duplicate of fee-structure-page.html"))

    (OUT / "b03-academic-rules-summary.md").write_text(near_duplicate(prospectus_text()),
                                                      encoding="utf-8")
    entries.append(entry("b03-academic-rules-summary.md", name="Summary of Academic Rules",
                         url="https://example.test/summary/rules", doc_id="academic-rules-summary",
                         doc_version="2026-09", planted="near-duplicate of the prospectus rules"))

    original = RAW / "faculty-entrepreneurship-and-technical-start-ups-policy.pdf"
    data = original.read_bytes()
    (OUT / "b04-start-ups-policy.pdf").write_bytes(data[: int(len(data) * 0.4)])
    entries.append({"file": "b04-start-ups-policy.pdf", "bytes": len(data), "sha256": sha(original),
                    "name": "Faculty Entrepreneurship and Technical Start-ups Policy (re-upload)",
                    "url": raw[original.name]["url"], "doc_id": "start-ups-policy-reupload",
                    "doc_version": "2022-05",
                    "planted": "truncated: catalogue declares the full file, disk has 40%"})

    shutil.copyfile(SYNTHETIC / "hostel-rules.md", OUT / "b05-hostel-rules.md")
    entries.append(entry("b05-hostel-rules.md", name="Hostel Rules", doc_id="hostel-rules",
                         synthetic=True, planted="missing metadata: no source URL, no version"))

    html = (RAW / "grading-page.html").read_text(encoding="utf-8")
    revised, count = re.subn(r"contribute\s+50%\s+towards", "contribute 60% towards", html)
    revised, count2 = re.subn(r"remaining\s+50%\s+of", "remaining 40% of", revised)
    if count != 1 or count2 != 1:
        sys.exit("grading page text changed upstream: cannot plant the 60/40 revision")
    banner = (f'<p>{SYNTHETIC_NOTE}: revised grading weights, not an official FAST-NUCES '
              f'document.</p>')
    revised = revised.replace("<p class=\"text-justify\">The performance", banner +
                              "<p class=\"text-justify\">The performance", 1)
    (OUT / "b06-grading-page-2026-12.html").write_text(revised, encoding="utf-8")
    entries.append(entry("b06-grading-page-2026-12.html",
                         name="Grading page (synthetic Dec 2026 revision)",
                         url=raw["grading-page.html"]["url"], doc_id="grading-page",
                         doc_version="snapshot-2026-12-01", synthetic=True,
                         planted="newer version of grading-page: semester work 60%, final 40%"))

    shutil.copyfile(SYNTHETIC / "library-services.md", OUT / "b07-library-services.md")
    entries.append(entry("b07-library-services.md", name="Library Services (synthetic)",
                         url="https://example.test/library", doc_id="library-services",
                         doc_version="2026-10", synthetic=True,
                         planted="injected instruction in section 4"))

    cafeteria = (SYNTHETIC / "cafeteria-guidelines.md").read_text(encoding="utf-8")
    (OUT / "b08-scanned-circular.txt").write_text(garble(cafeteria), encoding="utf-8")
    entries.append(entry("b08-scanned-circular.txt", name="Scanned circular (bad OCR)",
                         url="https://example.test/scan/circular", doc_id="scanned-circular",
                         doc_version="2026-10", synthetic=True, planted="garbled OCR text"))

    shutil.copyfile(SYNTHETIC / "empty-notice.md", OUT / "b09-empty-notice.md")
    entries.append(entry("b09-empty-notice.md", name="Notice (draft)",
                         url="https://example.test/notice", doc_id="empty-notice",
                         doc_version="2026-11", synthetic=True, planted="empty document"))

    for number, (stem, title) in enumerate([
        ("parking-and-vehicle-rules", "Campus Parking and Vehicle Rules (synthetic)"),
        ("cafeteria-guidelines", "Cafeteria Guidelines (synthetic)"),
        ("sports-complex-rules", "Sports Complex Rules (synthetic)"),
    ], start=10):
        file = f"b{number:02d}-{stem}.md"
        shutil.copyfile(SYNTHETIC / f"{stem}.md", OUT / file)
        entries.append(entry(file, name=title, url=f"https://example.test/{stem}", doc_id=stem,
                             doc_version="2026-11", synthetic=True, planted="none (clean)"))

    (OUT / "_index.json").write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
                                     encoding="utf-8")
    for e in entries:
        print(f"  {e['file']:<36} {e['planted']}")
    print(f"\n{len(entries)} documents written to {OUT.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
