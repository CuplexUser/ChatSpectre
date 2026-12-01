"""Compare when accounts join and leave a chat with the chapter/topic marks on a stream."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

_TIMESTAMP_RE = re.compile(r"^\s*(?:[-*•▶►]\s*)?\(?((?:\d{1,2}:)?\d{1,2}:\d{2})\)?\s*[-–—:|]?\s*(.+?)\s*$")


def parse_description_chapters(description: str | None) -> list[tuple[int, str]]:
    """Find lines like '12:34 Topic' or '1:02:03 - Topic' in a video description -> [(start_ms, label)]."""
    if not description:
        return []
    chapters: list[tuple[int, str]] = []
    for line in description.splitlines():
        match = _TIMESTAMP_RE.match(line)
        if not match:
            continue
        parts = [int(p) for p in match.group(1).split(":")]
        seconds = 0
        for part in parts:
            seconds = seconds * 60 + part
        chapters.append((seconds * 1000, match.group(2)[:200]))
    chapters.sort()
    return chapters


@dataclass
class StreamTopicContext:
    """Chapter starts that count as topic changes, and the share of the stream covered by join windows."""

    starts_ms: list[int]
    coverage: float


def topic_context(chapter_starts_ms: Sequence[int], duration_ms: int, join_window_ms: int) -> StreamTopicContext | None:
    # A chapter at the very start of the stream coincides with everyone arriving, so it says nothing.
    starts = sorted(s for s in chapter_starts_ms if s >= join_window_ms)
    if not starts or duration_ms <= 0:
        return None
    covered = 0
    last_end = -1
    for s in starts:
        begin = max(s, last_end)
        end = min(s + join_window_ms, duration_ms)
        if end > begin:
            covered += end - begin
        last_end = max(last_end, end)
    coverage = covered / duration_ms
    return StreamTopicContext(starts_ms=starts, coverage=max(coverage, 1e-3))


def joins_after_chapter(first_ms: int, ctx: StreamTopicContext, join_window_ms: int) -> bool:
    return any(s <= first_ms <= s + join_window_ms for s in ctx.starts_ms)


def topic_join_ratio(observations: Sequence[tuple[bool, float]]) -> tuple[float | None, int]:
    """observations: one (joined_right_after_a_chapter, chance_of_that) per stream with chapters.

    Returns (observed / expected joins, observed joins). A ratio well above 1 means the account tends to
    arrive right after topic changes rather than at random times.
    """
    if not observations:
        return None, 0
    joins = sum(1 for joined, _ in observations if joined)
    expected = sum(p for _, p in observations)
    return joins / max(expected, 1e-6), joins


def peri_event_histogram(
    event_offsets_ms: Sequence[int],
    chapter_starts_ms: Sequence[int],
    before_ms: int,
    after_ms: int,
    bin_ms: int = 30_000,
) -> tuple[list[int], list[int]]:
    """Histogram of events (joins or leaves) relative to each chapter start, summed over chapters.

    Returns (bin start offsets in ms relative to chapter start, counts).
    """
    edges = np.arange(-before_ms, after_ms + bin_ms, bin_ms)
    counts = np.zeros(len(edges) - 1, dtype=int)
    events = np.asarray(event_offsets_ms, dtype=float)
    for start in chapter_starts_ms:
        rel = events - start
        hist, _ = np.histogram(rel, bins=edges)
        counts += hist
    return [int(e) for e in edges[:-1]], [int(c) for c in counts]
