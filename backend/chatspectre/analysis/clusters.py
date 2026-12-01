"""Paraphrase clustering over normalized sentence embeddings.

Steps: cosine kNN graph -> keep edges above a similarity threshold -> connected components.
Every component is then refined with average-linkage agglomerative clustering to undo chaining.
"""

from __future__ import annotations

import numpy as np
from sklearn.cluster import AgglomerativeClustering, KMeans


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = np.arange(n)

    def find(self, x: int) -> int:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return int(root)

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def knn_edges(vectors: np.ndarray, k: int, threshold: float, batch: int = 2048) -> list[tuple[int, int]]:
    """Edges (i, j) where j is among i's k nearest neighbors and cosine similarity >= threshold."""
    n = len(vectors)
    edges: list[tuple[int, int]] = []
    if n < 2:
        return edges
    k_eff = min(k + 1, n)
    for start in range(0, n, batch):
        sims = vectors[start : start + batch] @ vectors.T
        top = np.argpartition(-sims, k_eff - 1, axis=1)[:, :k_eff]
        for row, neighbors in enumerate(top):
            i = start + row
            for j in neighbors:
                if j != i and sims[row, j] >= threshold:
                    edges.append((i, int(j)))
    return edges


def _split_component(vectors: np.ndarray, members: np.ndarray, threshold: float, max_size: int) -> list[np.ndarray]:
    sub = vectors[members]
    if len(members) > 4 * max_size:
        # Too big for O(n^2) agglomerative: carve into chunks first.
        n_chunks = int(np.ceil(len(members) / max_size))
        labels = KMeans(n_clusters=n_chunks, n_init=1, random_state=0).fit_predict(sub)
        parts: list[np.ndarray] = []
        for label in np.unique(labels):
            parts.extend(_split_component(vectors, members[labels == label], threshold, max_size))
        return parts
    labels = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage="average", distance_threshold=1.0 - threshold
    ).fit_predict(sub)
    return [members[labels == label] for label in np.unique(labels)]


def paraphrase_clusters(
    vectors: np.ndarray, threshold: float = 0.82, k: int = 15, max_component_size: int = 400
) -> list[np.ndarray]:
    """Group row indices of `vectors` (L2-normalized) into paraphrase clusters of size >= 2."""
    n = len(vectors)
    if n < 2:
        return []
    uf = _UnionFind(n)
    for i, j in knn_edges(vectors, k, threshold):
        uf.union(i, j)
    roots = np.array([uf.find(i) for i in range(n)])
    clusters: list[np.ndarray] = []
    for root in np.unique(roots):
        members = np.flatnonzero(roots == root)
        if len(members) < 2:
            continue
        if len(members) == 2:
            clusters.append(members)
        else:
            # Connected components chain loosely related texts (a~b, b~c, but a!~c). Average linkage keeps a group
            # only if its members are similar on average, which matches "rewordings of one message".
            clusters.extend(p for p in _split_component(vectors, members, threshold, max_component_size) if len(p) >= 2)
    return clusters
