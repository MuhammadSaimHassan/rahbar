"""Incremental retrieval-source updates (paper 4.2.4).

Unlike the Assignment 2 publisher (store.py), which writes a complete new collection
on every run, this keeps ONE collection per configuration and changes only what the
manifest says changed:

    unchanged document   -> nothing embedded
    changed document     -> its old chunks deleted, its new chunks added
    deleted document     -> its chunks deleted; count by doc_key proves zero remain
    superseded version   -> chunks kept, metadata status=archived / superseded=True,
                            so retrieval (where superseded == False) excludes them;
                            restore flips the metadata back without re-embedding

Every chunk carries doc_id, doc_key, title and status in addition to the A2 fields.
The collection's fixed metadata pins the embedding model, dimension and chunking;
a run with different settings must use a different CHROMA_COLLECTION.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from typing import Any

from .config import IndexerSettings
from .embed import validate_vectors
from .models import Chunk

PAGE = 1000


def collection_metadata(settings: IndexerSettings) -> dict[str, Any]:
    return {"hnsw:space": "cosine", "mode": "incremental", "embed_model": settings.embed_model,
            "dimension": settings.embed_dimension, "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap, "token_unit": "lexical-v1",
            "logical_collection": settings.collection}


def open_collection(client: Any, settings: IndexerSettings) -> Any:
    wanted = collection_metadata(settings)
    try:
        collection = client.get_collection(settings.collection)
    except Exception:  # does not exist yet
        return client.create_collection(name=settings.collection, metadata=wanted)
    actual = collection.metadata or {}
    pinned = ("mode", "embed_model", "dimension", "chunk_size", "chunk_overlap")
    mismatch = {k: (actual.get(k), wanted[k]) for k in pinned if actual.get(k) != wanted[k]}
    if mismatch:
        raise ValueError(f"collection {settings.collection} was built with other settings "
                         f"{mismatch}; use a new CHROMA_COLLECTION for a changed pipeline")
    return collection


def chunk_metadata(chunk: Chunk, record: dict[str, Any]) -> dict[str, str | int | bool]:
    archived = record["status"] == "archived"
    return {**chunk.metadata(), "superseded": archived, "status": record["status"],
            "doc_id": record["doc_id"], "doc_key": record["key"],
            "title": str(record.get("title") or ""), "doc_sha256": record["sha256"]}


def add_chunks(collection: Any, chunks: list[Chunk], vectors: list[list[float]],
               record: dict[str, Any], settings: IndexerSettings) -> int:
    vectors = validate_vectors(vectors, len(chunks), settings.embed_dimension)
    for offset in range(0, len(chunks), settings.store_batch_size):
        batch = chunks[offset:offset + settings.store_batch_size]
        collection.upsert(ids=[c.id for c in batch], documents=[c.text for c in batch],
                          embeddings=vectors[offset:offset + len(batch)],
                          metadatas=[chunk_metadata(c, record) for c in batch])
    return len(chunks)


def ids_for(collection: Any, key: str) -> list[str]:
    return list(collection.get(where={"doc_key": key}, include=[])["ids"])


def delete_doc(collection: Any, key: str) -> int:
    ids = ids_for(collection, key)
    if ids:
        collection.delete(ids=ids)
    left = ids_for(collection, key)
    if left:
        raise RuntimeError(f"{len(left)} chunks of {key} survived deletion")
    return len(ids)


def set_status(collection: Any, key: str, status: str) -> int:
    rows = collection.get(where={"doc_key": key}, include=["metadatas"])
    metadatas = [{**meta, "status": status, "superseded": status == "archived"}
                 for meta in rows["metadatas"]]
    if rows["ids"]:
        collection.update(ids=rows["ids"], metadatas=metadatas)
    return len(rows["ids"])


def counts_by_doc(collection: Any) -> dict[str, dict[str, int]]:
    """Chunk counts per doc_key and status, read back from the vector store itself."""
    counts: Counter[tuple[str, str]] = Counter()
    offset = 0
    while True:
        rows = collection.get(include=["metadatas"], limit=PAGE, offset=offset)
        for meta in rows["metadatas"]:
            counts[(str(meta.get("doc_key", "<none>")), str(meta.get("status", "<none>")))] += 1
        if len(rows["ids"]) < PAGE:
            break
        offset += PAGE
    result: dict[str, dict[str, int]] = {}
    for (key, status), count in sorted(counts.items()):
        result.setdefault(key, {})[status] = count
    return result


def manifest_digest(documents: dict[str, dict]) -> str:
    digest = hashlib.sha256()
    for key in sorted(documents):
        record = documents[key]
        digest.update(json.dumps([key, record["sha256"], record["status"],
                                  sorted(record["chunk_ids"])]).encode("utf-8"))
    return digest.hexdigest()


def publish(connection: Any, settings: IndexerSettings, documents: dict[str, dict],
            chunk_count: int) -> str:
    """Point the API at the updated collection and drop the previous generation's cache.

    The generation changes on every content change so cached answers are invalidated.
    """
    logical = settings.collection
    active_key = f"rahbar:index:{logical}:active"
    generation = uuid.uuid4().hex
    previous = connection.get(active_key)
    old_generation = json.loads(previous)["generation"] if previous else "bootstrap"
    keys = list(connection.scan_iter(match=f"rahbar:cache:{logical}:{old_generation}:*"))
    catalog = json.dumps({
        "collection": settings.collection, "generation": generation, "mode": "incremental",
        "embed_model": settings.embed_model, "dimension": settings.embed_dimension,
        "chunk_count": chunk_count, "chunks_sha256": manifest_digest(documents),
    })
    with connection.pipeline(transaction=True) as transaction:
        transaction.set(active_key, catalog)
        for offset in range(0, len(keys), 500):
            transaction.unlink(*keys[offset:offset + 500])
        transaction.execute()
    return generation
