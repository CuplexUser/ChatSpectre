import json

import pytest
from fastapi import HTTPException

from chatspectre.api.routes_analysis import list_authors
from chatspectre.db import utcnow


@pytest.fixture
def run(conn):
    conn.execute(
        "INSERT INTO analysis_runs(run_id, started_at, params, status) VALUES(1, ?, ?, 'done')",
        (utcnow(), json.dumps({"flag_score": 2.5})),
    )
    # (author, messages, score)
    for author, msgs, score in (("a", 5, 3.0), ("b", 25, 1.0), ("c", 40, 4.0), ("d", 20, 0.5)):
        conn.execute("INSERT INTO authors(author_id, display_name) VALUES(?, ?)", (author, author.upper()))
        conn.execute(
            "INSERT INTO author_features(run_id, author_id, msg_count, score, reasons) VALUES(1, ?, ?, ?, '[]')",
            (author, msgs, score),
        )
    return conn


def _list(conn, **kw):
    defaults = dict(run_id=None, flagged_only=False, search=None, video_id=None, filters=None, sort="score",
                    order="desc", page=0, page_size=50)
    return list_authors(conn, **{**defaults, **kw})


def test_filters_apply_to_all_accounts_not_one_page(run):
    out = _list(run, filters=json.dumps([{"field": "msg_count", "operator": ">=", "value": 20}]), page_size=1)
    assert out["total"] == 3
    assert out["stats"] == {"in_scope": 4, "flagged": 2, "shown": 3, "flagged_shown": 1}
    assert [r["author_id"] for r in out["items"]] == ["c"]


def test_score_filter_is_numeric(run):
    out = _list(run, filters=json.dumps([{"field": "score", "operator": ">", "value": "2.5"}]))
    assert {r["author_id"] for r in out["items"]} == {"a", "c"}


def test_filter_without_a_value_is_ignored(run):
    assert _list(run, filters=json.dumps([{"field": "score", "operator": ">", "value": ""}]))["total"] == 4


def test_unknown_filter_field_is_rejected(run):
    with pytest.raises(HTTPException):
        _list(run, filters=json.dumps([{"field": "1; DROP TABLE authors", "operator": "=", "value": 1}]))


def test_stream_messages_newest_first_returns_the_latest(run):
    from chatspectre.api.routes_streams import messages

    run.execute("INSERT INTO channels(channel_id, title, added_at) VALUES('UCx', 'X', ?)", (utcnow(),))
    run.execute("INSERT INTO streams(video_id, channel_id) VALUES('v', 'UCx')")
    for i in range(5):
        run.execute(
            "INSERT INTO messages(message_id, video_id, author_id, raw_text, ts_us, offset_ms, msg_type) "
            "VALUES(?, 'v', 'a', ?, ?, ?, 'text')",
            (f"m{i}", f"msg {i}", i * 1000, i * 1000),
        )
    def ids(order):
        return [m["message_id"] for m in messages("v", run, limit=2, flagged_only=False, author_id=None, order=order)]
    assert ids("asc") == ["m0", "m1"]
    assert ids("desc") == ["m4", "m3"]


def _streams(conn):
    conn.execute("INSERT INTO channels(channel_id, title, added_at) VALUES('UCx', 'Channel X', ?)", (utcnow(),))
    conn.execute("INSERT INTO streams(video_id, channel_id, title) VALUES('v', 'UCx', 'Stream V')")
    conn.execute("INSERT INTO streams(video_id, channel_id, title) VALUES('w', 'UCx', 'Stream W')")
    for mid, video, author, ts in (("m1", "v", "a", 10), ("m2", "v", "a", 20), ("m3", "w", "a", 30), ("m4", "w", "a", 50), ("m5", "v", "b", 60)):
        conn.execute(
            "INSERT INTO messages(message_id, video_id, author_id, raw_text, ts_us, offset_ms) VALUES(?, ?, ?, ?, ?, ?)",
            (mid, video, author, f"text {mid}", ts, ts),
        )


def test_moderated_messages_are_listed_with_their_channel(run):
    from chatspectre.api.routes_analysis import get_author

    _streams(run)
    for kind, video, ts, message, author in (
        ("deleted", "v", 99, "m2", None),
        ("deleted", "v", 99, "m5", None),  # somebody else's
        ("deleted", "v", 99, "unknown", None),  # never recorded, so nobody knows whose it was
        ("banned", "w", 40, None, "a"),
    ):
        run.execute(
            "INSERT INTO mod_events(video_id, ts_us, kind, target_message_id, target_author_id) VALUES(?, ?, ?, ?, ?)",
            (video, ts, kind, message, author),
        )
    out = get_author("a", run)["moderation"]
    assert [(e["kind"], e["channel_title"], e["stream_title"], [m["raw_text"] for m in e["messages"]]) for e in out] == [
        ("banned", "Channel X", "Stream W", ["text m3"]),  # not m4, posted after the ban ended
        ("deleted", "Channel X", "Stream V", ["text m2"]),
    ]
    assert get_author("c", run)["moderation"] == []


def _score_run(conn, run_id, day, scores):
    from chatspectre.db import save_scores

    conn.execute(
        "INSERT INTO analysis_runs(run_id, started_at, params, status) VALUES(?, ?, '{}', 'done')", (run_id, f"2026-12-{day:02}T00:00:00Z")
    )
    for author, score in scores.items():
        conn.execute(
            "INSERT INTO author_features(run_id, author_id, msg_count, score, reasons) VALUES(?, ?, 1, ?, '[]')", (run_id, author, score)
        )
    save_scores(conn)


def test_high_and_mean_score_outlive_the_runs(conn):
    from chatspectre.api.routes_analysis import get_author

    for author, first_seen in (("old", "2026-12-01T00:00:00Z"), ("new", "2026-12-02T12:00:00Z"), ("clean", "2026-12-01T00:00:00Z")):
        conn.execute("INSERT INTO authors(author_id, display_name, first_seen) VALUES(?, ?, ?)", (author, author, first_seen))
    _score_run(conn, 1, 1, {"old": 4.0, "clean": 0.0})
    _score_run(conn, 2, 2, {"old": 0.0, "clean": 0.0})
    _score_run(conn, 3, 3, {"old": 2.0, "new": 3.0, "clean": 0.0})
    conn.execute("DELETE FROM analysis_runs WHERE run_id < 3")  # pruned

    def history(author):
        return get_author(author, conn)["score_history"]

    assert history("old") == {"high": 4.0, "mean": 2.0, "runs": 3, "high_at": "2026-12-01T00:00:00Z"}  # the 0 counts
    assert history("new") == {"high": 3.0, "mean": 3.0, "runs": 1, "high_at": "2026-12-03T00:00:00Z"}
    assert history("clean") == {"high": 0, "mean": 0, "runs": 3, "high_at": None}

    items = _list(conn, sort="high_score")["items"]
    assert [(i["author_id"], i["high_score"], i["mean_score"]) for i in items] == [("old", 4.0, 2.0), ("new", 3.0, 3.0), ("clean", 0, 0)]
    was_flagged = json.dumps([{"field": "high_score", "operator": ">=", "value": 4}])
    assert [i["author_id"] for i in _list(conn, filters=was_flagged)["items"]] == ["old"]


def test_existing_runs_are_added_to_the_score_history(run):
    from chatspectre.db import init_db

    init_db(run)
    init_db(run)
    assert dict(run.execute("SELECT author_id, score FROM score_history").fetchall()) == {"a": 3.0, "b": 1.0, "c": 4.0, "d": 0.5}
