import numpy as np

from chatspectre.analysis.clusters import paraphrase_clusters


def _normalize(m):
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def test_groups_near_duplicates_and_ignores_noise():
    rng = np.random.default_rng(0)
    centers = _normalize(rng.normal(size=(3, 64)))
    groups = [_normalize(c + rng.normal(scale=0.05, size=(8, 64))) for c in centers]
    noise = _normalize(rng.normal(size=(40, 64)))
    vectors = np.vstack([*groups, noise]).astype(np.float32)
    clusters = paraphrase_clusters(vectors, threshold=0.8, k=10)
    found = sorted(sorted(c.tolist()) for c in clusters)
    assert found == [list(range(0, 8)), list(range(8, 16)), list(range(16, 24))]


def test_large_component_is_split():
    rng = np.random.default_rng(1)
    centers = _normalize(rng.normal(size=(2, 32)))
    a = _normalize(centers[0] + rng.normal(scale=0.03, size=(30, 32)))
    b = _normalize(centers[1] + rng.normal(scale=0.03, size=(30, 32)))
    # A bridge of points between the two groups chains them into one connected component.
    bridge = _normalize(np.linspace(centers[0], centers[1], 40) + rng.normal(scale=0.001, size=(40, 32)))
    vectors = np.vstack([a, b, bridge]).astype(np.float32)
    clusters = paraphrase_clusters(vectors, threshold=0.9, k=10, max_component_size=50)
    assert len(clusters) >= 2
    assert max(len(c) for c in clusters) < len(vectors)
