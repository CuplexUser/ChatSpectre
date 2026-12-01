"""Per-account timing features. Pure functions so they are easy to test."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass
class TimingFeatures:
    msg_count: int
    rate_per_min: float | None
    iat_median_s: float | None
    iat_cv: float | None
    n_iats: int
    burst_max: int


def inter_arrival_times(times_by_stream: Sequence[Sequence[float]]) -> np.ndarray:
    """Gaps in seconds between consecutive messages, never crossing from one stream into another."""
    gaps = [np.diff(np.sort(np.asarray(t, dtype=float))) for t in times_by_stream if len(t) > 1]
    return np.concatenate(gaps) if gaps else np.empty(0)


def max_in_window(times: Sequence[float], window_s: float) -> int:
    """Largest number of messages inside any sliding window of `window_s` seconds."""
    if len(times) == 0:
        return 0
    arr = np.sort(np.asarray(times, dtype=float))
    ends = np.searchsorted(arr, arr + window_s, side="right")
    return int((ends - np.arange(len(arr))).max())


def timing_features(times_by_stream: Sequence[Sequence[float]], burst_window_s: float = 60) -> TimingFeatures:
    """`times_by_stream` holds one list of message times (seconds) per stream the author posted in."""
    msg_count = sum(len(t) for t in times_by_stream)
    iats = inter_arrival_times(times_by_stream)
    # Exact-zero gaps come from duplicate timestamps; they would make the CV meaningless.
    iats = iats[iats > 0]
    if len(iats) >= 2:
        mean = float(iats.mean())
        iat_cv = float(iats.std() / mean) if mean > 0 else None
        iat_median = float(np.median(iats))
    elif len(iats) == 1:
        iat_cv, iat_median = None, float(iats[0])
    else:
        iat_cv, iat_median = None, None
    active_s = sum(max(t) - min(t) for t in times_by_stream if len(t) > 1)
    rate = msg_count / max(active_s / 60.0, 1.0) if msg_count else None
    burst = max((max_in_window(t, burst_window_s) for t in times_by_stream), default=0)
    return TimingFeatures(
        msg_count=msg_count,
        rate_per_min=rate,
        iat_median_s=iat_median,
        iat_cv=iat_cv,
        n_iats=int(len(iats)),
        burst_max=burst,
    )
