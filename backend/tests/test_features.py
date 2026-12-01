import numpy as np

from chatspectre.analysis.features import inter_arrival_times, max_in_window, timing_features


def test_regular_poster_has_low_cv():
    rng = np.random.default_rng(0)
    times = np.cumsum(45 + rng.uniform(-1, 1, 40))
    f = timing_features([times.tolist()])
    assert f.msg_count == 40
    assert f.iat_cv is not None and f.iat_cv < 0.05
    assert 44 < f.iat_median_s < 46


def test_poisson_poster_has_cv_near_one():
    rng = np.random.default_rng(1)
    times = np.cumsum(rng.exponential(60, 400))
    f = timing_features([times.tolist()])
    assert 0.8 < f.iat_cv < 1.2


def test_gaps_never_cross_streams():
    gaps = inter_arrival_times([[0, 10, 20], [1000, 1010]])
    assert sorted(gaps.tolist()) == [10, 10, 10]


def test_burst_window():
    assert max_in_window([0, 1, 2, 3, 100, 101], 60) == 4
    assert max_in_window([], 60) == 0
