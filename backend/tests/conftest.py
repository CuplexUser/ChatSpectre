from __future__ import annotations

import hashlib
import re

import numpy as np
import pytest

from chatspectre.db import connect, init_db


class HashEmbedder:
    """Bag-of-words hashing embedder: deterministic and fast, good enough for reworded copies."""

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for i, text in enumerate(texts):
            for token in re.findall(r"[a-z0-9']+", text.lower()):
                out[i, int(hashlib.md5(token.encode()).hexdigest(), 16) % 384] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "test.db")
    init_db(c)
    yield c
    c.close()


@pytest.fixture
def embedder():
    return HashEmbedder()
