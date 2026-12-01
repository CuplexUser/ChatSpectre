from chatspectre.analysis.topic_timing import (
    joins_after_chapter,
    parse_description_chapters,
    peri_event_histogram,
    topic_context,
    topic_join_ratio,
)


def test_parse_description_chapters():
    desc = "Welcome!\n0:00 Intro\n12:34 - Economy\n1:02:03 | Q&A\nsee you at the end"
    assert parse_description_chapters(desc) == [(0, "Intro"), (754_000, "Economy"), (3_723_000, "Q&A")]


def test_join_ratio_above_chance_for_topic_triggered_account():
    ctx = topic_context([0, 1_200_000, 3_000_000], duration_ms=5_400_000, join_window_ms=120_000)
    assert ctx is not None and ctx.starts_ms == [1_200_000, 3_000_000]
    assert joins_after_chapter(1_230_000, ctx, 120_000)
    assert not joins_after_chapter(600_000, ctx, 120_000)
    ratio, joins = topic_join_ratio([(True, ctx.coverage)] * 3)
    assert joins == 3 and ratio > 10


def test_peri_event_histogram_counts_relative_to_chapter():
    bins, counts = peri_event_histogram(
        [1_000_000 + 45_000, 1_000_000 - 10_000], [1_000_000], 60_000, 60_000, 30_000
    )
    assert bins == [-60_000, -30_000, 0, 30_000]
    assert counts == [0, 1, 0, 1]
