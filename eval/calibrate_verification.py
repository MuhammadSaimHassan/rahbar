#!/usr/bin/env python3
"""Measure the verification-stage signals on Batch A and Batch B (Part A1).

    OLLAMA_URL=http://localhost:11434 python eval/calibrate_verification.py

For every document: the quality features, and for every pair of different documents
the cosine similarity of their document vectors (the same function the ingestion Job
uses). The output justifies MIN_* quality limits and NEAR_DUPLICATE_THRESHOLD: the
threshold must sit above every pair of genuinely different documents and below the
planted near-duplicate. Writes eval/results/verification-calibration.json.

Pages that need OCR are skipped here (no Tesseract outside the image), so the scanned
2023 rules are measured with OCR disabled; the cluster Job OCRs them.
"""

from __future__ import annotations

import itertools
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "indexer"))

from pipeline.clean import clean  # noqa: E402
from pipeline.config import get_settings  # noqa: E402
from pipeline.embed import embed  # noqa: E402
from pipeline.extract import extract  # noqa: E402
from pipeline.ingest import discover_inbox, document_vector  # noqa: E402
from pipeline.verify import cosine, full_text, quality_features  # noqa: E402


def main() -> int:
    os.environ.setdefault("OLLAMA_URL", "http://localhost:11434")
    settings = get_settings()
    docs = []
    for batch, folder in (("A", ROOT / "corpus" / "raw"), ("B", ROOT / "corpus" / "batches" / "batch-b")):
        for path, meta in discover_inbox(folder):
            try:
                document = clean(extract(str(path), "x", False, ocr_enabled=False))
                text, error = full_text(document), None
            except Exception as exc:
                document, text, error = None, "", f"{type(exc).__name__}"
            features = quality_features(text, document)
            vector = document_vector(text, settings, embed) if text.strip() else None
            docs.append({"batch": batch, "file": path.name, "doc_id": meta.get("doc_id"),
                         "error": error, **{k: round(v, 4) for k, v in features.items()},
                         "vector": vector})
            print(f"  {batch} {path.name:<62} chars={int(features['characters']):>7} "
                  f"clean={features['clean_ratio']:.3f} moji={features['mojibake_ratio']:.4f} "
                  f"word={features['wordlike_ratio']:.3f} empty_pages={features['empty_page_ratio']:.2f}"
                  f"{' ERROR ' + error if error else ''}")
    pairs = []
    for a, b in itertools.combinations([d for d in docs if d["vector"]], 2):
        if a["doc_id"] and a["doc_id"] == b["doc_id"]:
            continue  # versions of one document: the recency check's job
        pairs.append({"a": a["file"], "b": b["file"], "cosine": round(cosine(a["vector"], b["vector"]), 4)})
    pairs.sort(key=lambda p: -p["cosine"])
    print("\nHighest document-pair cosines (different doc_id):")
    for pair in pairs[:12]:
        print(f"  {pair['cosine']:.4f}  {pair['a']}  ~  {pair['b']}")
    out = ROOT / "eval" / "results" / "verification-calibration.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"embed_model": settings.embed_model,
                               "documents": [{k: v for k, v in d.items() if k != "vector"} for d in docs],
                               "pairs": pairs}, indent=2) + "\n", encoding="utf-8")
    print(f"\nwritten {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
