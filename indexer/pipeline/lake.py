"""The RAGOps data lake (paper 4.2.3): accepted, archived and quarantined documents
plus the manifest that ties every document version to its chunks in the vector store.

Layout under LAKE_DIR (a PersistentVolumeClaim on the cluster):

    docs/<doc_id>/<version>/<file>       active versions (served by retrieval)
    archive/<doc_id>/<version>/<file>    superseded versions (indexed, excluded by metadata)
    quarantine/<run_id>/<file>           failed verification, never indexed (+ .reason.json)
    deleted/<run_id>/<file>              explicitly deleted versions, kept for audit
    reports/<run_id>/                    verification and ingestion reports per run
    state/manifest.json                  the registry below
    ocr-cache/                           OCR text keyed by file hash

The manifest is the single source of truth for what the index should contain:

    documents: {doc_key: record}   doc_key = "<doc_id>@<version>"
    quarantine: {sha256: {...}}    so an unchanged bad file is not re-processed
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

SCHEMA = 1


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "document"


def version_key(version: str) -> tuple[int, ...]:
    """Order versions such as 2023-08 < 2026-06 or snapshot-2026-11-04 < snapshot-2026-12-01."""
    return tuple(int(part) for part in re.findall(r"\d+", version or ""))


def doc_key(doc_id: str, version: str) -> str:
    return f"{doc_id}@{version}"


def run_id() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


class Lake:
    """Files are shared by every collection; each collection (retrieval source) has its own
    manifest, so a candidate collection built with other settings starts empty (Part C/F3)."""

    def __init__(self, root: str | Path, collection: str = "rahbar") -> None:
        self.root = Path(root)
        for name in ("docs", "archive", "quarantine", "deleted", "reports", "state", "ocr-cache"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / "state" / f"manifest-{slug(collection)}.json"
        legacy = self.root / "state" / "manifest.json"
        if collection == "rahbar" and legacy.exists() and not self.manifest_path.exists():
            os.replace(legacy, self.manifest_path)  # A3 Part A wrote one shared manifest
        # The live collection keeps docs/<doc>/<version>; others get docs/<collection>/...
        self.prefix = Path() if collection == "rahbar" else Path(slug(collection))

    # -- manifest -------------------------------------------------------------------
    def load(self) -> dict[str, Any]:
        if self.manifest_path.exists():
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if manifest.get("schema") != SCHEMA:
                raise ValueError("unsupported manifest schema")
            return manifest
        return {"schema": SCHEMA, "documents": {}, "quarantine": {}, "history": []}

    def save(self, manifest: dict[str, Any]) -> None:
        """Atomic write: a crash leaves either the old or the new manifest, never half."""
        pending = self.manifest_path.with_suffix(".json.tmp")
        pending.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
        os.replace(pending, self.manifest_path)

    # -- files ----------------------------------------------------------------------
    def place(self, area: str, doc_id: str, version: str, source: Path) -> str:
        """Copy an inbox file into docs/ or archive/; return its lake-relative path."""
        target = self.root / area / self.prefix / slug(doc_id) / slug(version) / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return target.relative_to(self.root).as_posix()

    def move(self, relative: str, area: str, doc_id: str, version: str) -> str:
        """Move a lake file between docs/ and archive/ (archive or restore)."""
        current = self.root / relative
        target = self.root / area / self.prefix / slug(doc_id) / slug(version) / current.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if current.exists():
            shutil.move(str(current), target)
        return target.relative_to(self.root).as_posix()

    def quarantine(self, run: str, source: Path, reasons: dict[str, Any]) -> str:
        target = self.root / "quarantine" / run / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        target.with_name(target.name + ".reason.json").write_text(
            json.dumps(reasons, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return target.relative_to(self.root).as_posix()

    def retire(self, run: str, relative: str) -> str:
        current = self.root / relative
        target = self.root / "deleted" / run / current.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if current.exists():
            shutil.move(str(current), target)
        return target.relative_to(self.root).as_posix()

    def report_dir(self, run: str) -> Path:
        path = self.root / "reports" / run
        path.mkdir(parents=True, exist_ok=True)
        return path
