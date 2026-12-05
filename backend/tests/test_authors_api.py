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
