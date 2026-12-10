import pytest

from chatspectre.api.routes_analysis import stats
from chatspectre.api.routes_streams import list_streams, messages, timeline
from chatspectre.db import utcnow

START_US = 1_700_000_000_000_000  # 2023-11-14T22:13:20Z


@pytest.fixture
def streams(conn):
    """A watched channel and one that is no longer watched."""
    for channel, tracked in (("on", 1), ("off", 0)):
        conn.execute("INSERT INTO channels(channel_id, title, tracked, added_at) VALUES(?, ?, ?, ?)", (channel, channel, tracked, utcnow()))
    for vid, channel, status, state, msgs in (
        ("watched", "on", "live", "none", 0),
        ("ignored", "off", "live", "none", 0),
        ("ignored_past", "off", "completed", "none", 0),
        ("being_recorded", "off", "live", "recording", 0),
        ("recorded", "off", "completed", "done", 12),
    ):
        conn.execute(
            "INSERT INTO streams(video_id, channel_id, live_status, record_state, msg_count) VALUES(?, ?, ?, ?, ?)",
            (vid, channel, status, state, msgs),
        )
    return conn


def _ids(conn, **kw):
    return {s["video_id"] for s in list_streams(conn, **kw)}


def test_unwatched_channels_list_only_what_was_recorded(streams):
    assert _ids(streams) == {"watched", "being_recorded", "recorded"}
    assert _ids(streams, status="live") == {"watched", "being_recorded"}
    out = stats(streams)
    assert (out["streams"], out["live"]) == (3, 2)


def test_picking_an_unwatched_channel_lists_all_its_streams(streams):
    assert _ids(streams, channel_id="off") == {"ignored", "ignored_past", "being_recorded", "recorded"}


def _say(conn, mid, seconds, offset_ms):
    conn.execute("INSERT OR IGNORE INTO authors(author_id, display_name) VALUES('a', 'A')")
    conn.execute(
        "INSERT INTO messages(message_id, video_id, author_id, raw_text, ts_us, offset_ms) VALUES(?, 'watched', 'a', ?, ?, ?)",
        (mid, mid, START_US + seconds * 1_000_000, offset_ms),
    )


def _log(conn, order="asc"):
    return [(m["message_id"], m["offset_ms"]) for m in messages("watched", conn, limit=50, flagged_only=False, author_id=None, order=order)]


def test_messages_from_before_the_start_are_shown(streams):
    for mid, seconds in (("early", -90), ("just", -1), ("after", 5)):
        _say(streams, mid, seconds, seconds * 1000)
    assert _log(streams) == [("early", -90_000), ("just", -1_000), ("after", 5_000)]
    assert [m for m, _ in _log(streams, "desc")] == ["after", "just", "early"]
    buckets = timeline("watched", streams, bucket_s=60)["buckets"]
    assert [(b["t_ms"], b["total"]) for b in buckets] == [(-120_000, 1), (-60_000, 1), (0, 1)]


def test_waiting_room_is_timed_by_the_scheduled_start(streams):
    streams.execute("UPDATE streams SET live_status = 'upcoming', scheduled_start = '2023-11-14T22:13:20Z' WHERE video_id = 'watched'")
    _say(streams, "waiting", -30, None)
    assert _log(streams) == [("waiting", -30_000)]
    assert [b["t_ms"] for b in timeline("watched", streams, bucket_s=60)["buckets"]] == [-60_000]


def test_waiting_room_without_a_schedule_is_still_listed(streams):
    _say(streams, "waiting", -30, None)
    assert _log(streams) == [("waiting", None)]
    assert timeline("watched", streams, bucket_s=60)["buckets"] == []
