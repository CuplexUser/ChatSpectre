"""Sentence embeddings for normalized chat texts, computed once per unique text and cached in SQLite."""

from __future__ import annotations

import logging
import sqlite3
from functools import lru_cache
from typing import Protocol

import numpy as np

from ..config import settings
from ..db import transaction

log = logging.getLogger(__name__)

DIM = 384


class Embedder(Protocol):
    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str | None = None) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name or settings.embedding_model, device="cpu")

    def encode(self, texts: list[str]) -> np.ndarray:
        vecs = self.model.encode(texts, batch_size=128, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


@lru_cache(maxsize=1)
def default_embedder() -> Embedder:
    return SentenceTransformerEmbedder()


def embed_missing(conn: sqlite3.Connection, min_tokens: int, embedder: Embedder | None = None, chunk: int = 2048) -> int:
    """Embed every eligible text without an embedding. Returns how many were embedded."""
    rows = conn.execute(
        "SELECT text_id, norm_text FROM texts WHERE embedding IS NULL AND token_count >= ?", (min_tokens,)
    ).fetchall()
    if not rows:
        return 0
    embedder = embedder or default_embedder()
    for start in range(0, len(rows), chunk):
        part = rows[start : start + chunk]
        vecs = embedder.encode([r["norm_text"] for r in part])
        with transaction(conn):
            conn.executemany(
                "UPDATE texts SET embedding = ? WHERE text_id = ?",
                [(vec.astype(np.float32).tobytes(), r["text_id"]) for vec, r in zip(vecs, part, strict=True)],
            )
        log.info("Embedded %d/%d texts", min(start + chunk, len(rows)), len(rows))
    return len(rows)


def load_embeddings(conn: sqlite3.Connection, min_tokens: int) -> tuple[np.ndarray, np.ndarray]:
    """(text_ids, matrix) for all eligible texts that have embeddings."""
    rows = conn.execute(
        "SELECT text_id, embedding FROM texts WHERE embedding IS NOT NULL AND token_count >= ?", (min_tokens,)
    ).fetchall()
    if not rows:
        return np.empty(0, dtype=np.int64), np.empty((0, DIM), dtype=np.float32)
    ids = np.array([r["text_id"] for r in rows], dtype=np.int64)
    mat = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    return ids, mat
