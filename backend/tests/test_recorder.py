import threading

from chatspectre.collect.recorder import Recorder
from chatspectre.db import connect


class FakeSource:
    def __init__(self, n, block_after=False):
        self.n = n
        self.block_after = block_after
        self.closed = threading.Event()

    def iter_items(self, video_id, status):
        for i in range(self.n):
            yield {
                "message_id": f"m{i}",
                "message": f"message number {i}",
                "message_type": "text_message",
                "timestamp": 1_700_000_000_000_000 + i * 1_000_000,
                "author": {"name": f"user{i % 3}", "id": f"UC{i % 3}"},
            }
        yield {"message_type": "ban_user", "action_type": "remove_chat_item", "target_message_id": "m0"}
        if self.block_after:
            self.closed.wait(30)  # like a quiet live chat: no more items until closed

    def close(self):
        self.closed.set()


def _setup(path, live_status):
    c = connect(path)
    from chatspectre.db import init_db

    init_db(c)
    c.execute("INSERT INTO channels(channel_id, title, added_at) VALUES('UCch', 'c', 'now')")
    c.execute(
        "INSERT INTO streams(video_id, channel_id, live_status, actual_start, record_state) "
        "VALUES('vid', 'UCch', ?, '2023-11-14T22:13:20Z', 'queued')",
        (live_status,),
    )
    return c


def test_replay_runs_to_completion(tmp_path):
    db = tmp_path / "r.db"
    c = _setup(db, "completed")
    rec = Recorder("vid", source=FakeSource(25), db_path=db)
    rec.start()
    rec.join(10)
    assert not rec.is_alive()
    row = c.execute("SELECT record_state, record_mode, msg_count FROM streams").fetchone()
    assert tuple(row) == ("done", "replay", 25)
    assert c.execute("SELECT COUNT(*) FROM mod_events WHERE kind = 'deleted'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'enrich'").fetchone()[0] == 1


def test_stop_flushes_and_closes_a_quiet_live_chat(tmp_path):
    db = tmp_path / "l.db"
    c = _setup(db, "live")
    source = FakeSource(5, block_after=True)
    rec = Recorder("vid", source=source, db_path=db)
    rec.start()
    for _ in range(50):
        if rec.inserted or c.execute("SELECT msg_count FROM streams").fetchone()[0]:
            break
        threading.Event().wait(0.1)
    rec.stop()
    rec.join(5)
    assert not rec.is_alive()
    assert source.closed.is_set()
    row = c.execute("SELECT record_state, record_mode, msg_count FROM streams").fetchone()
    assert tuple(row) == ("stopped", "live", 5)


START = "2023-11-14T22:13:20Z"
START_US = 1_700_000_000_000_000


class WaitingRoomSource:
    """Chat that is open before the stream is: one message per connection, then quiet until closed."""

    def __init__(self, fail_first=False):
        self.fail_first = fail_first
        self.statuses: list[str] = []

    def iter_items(self, video_id, status):
        self.statuses.append(status)
        if self.fail_first and len(self.statuses) == 1:
            raise type("ChatDisabled", (Exception,), {})("no chat yet")  # final for a stream that is live
        closed = self.closed = threading.Event()
        before = status == "upcoming"
        yield {
            "message_id": status,
            "message": status,
            "message_type": "text_message",
            "timestamp": START_US + (-60 if before else 5) * 1_000_000,
            "author": {"name": "user", "id": "UC1"},
        }
        if before:
            closed.wait(30)

    def close(self):
        self.closed.set()


def _until(condition, seconds=10):
    for _ in range(int(seconds / 0.05)):
        if condition():
            return True
        threading.Event().wait(0.05)
    return False


def _waiting_room(tmp_path, monkeypatch, **kw):
    monkeypatch.setattr(Recorder, "STATUS_CHECK_S", 0.05)
    db = tmp_path / "w.db"
    c = _setup(db, "upcoming")
    c.execute("UPDATE streams SET actual_start = NULL")
    source = WaitingRoomSource(**kw)
    return c, source, Recorder("vid", source=source, db_path=db)


def test_waiting_room_is_recorded_and_carries_over_into_the_stream(tmp_path, monkeypatch):
    c, source, rec = _waiting_room(tmp_path, monkeypatch)
    rec.start()
    assert _until(lambda: c.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1)
    assert c.execute("SELECT record_state, record_mode FROM streams").fetchone()[:] == ("recording", "live")
    assert c.execute("SELECT offset_ms FROM messages").fetchone()[0] is None  # 0:00 is not known yet

    c.execute("UPDATE streams SET live_status = 'live', actual_start = ?", (START,))
    rec.join(10)
    assert not rec.is_alive()
    assert source.statuses == ["upcoming", "live"]
    assert dict(c.execute("SELECT message_id, offset_ms FROM messages").fetchall()) == {"upcoming": -60_000, "live": 5_000}
    assert c.execute("SELECT record_state FROM streams").fetchone()[0] == "done"


def test_waiting_room_that_is_not_open_yet_is_not_an_error(tmp_path, monkeypatch):
    c, source, rec = _waiting_room(tmp_path, monkeypatch, fail_first=True)
    rec.start()
    note = "SELECT record_state, record_error FROM streams"
    assert _until(lambda: c.execute(note).fetchone()[1] is not None)
    assert c.execute(note).fetchone()[:] == ("recording", "Waiting for the chat to open")
    c.execute("UPDATE streams SET live_status = 'live', actual_start = ?", (START,))
    rec.join(10)
    assert source.statuses == ["upcoming", "live"]
    assert c.execute(note).fetchone()[:] == ("done", None)


def test_canceled_stream_ends_its_waiting_room(tmp_path, monkeypatch):
    c, _, rec = _waiting_room(tmp_path, monkeypatch)
    rec.start()
    assert _until(lambda: c.execute("SELECT record_state FROM streams").fetchone()[0] == "recording")
    c.execute("UPDATE streams SET live_status = 'unavailable'")
    rec.join(10)
    assert c.execute("SELECT record_state, record_error FROM streams").fetchone()[:] == ("error", "Video is no longer available")


def test_waiting_room_can_be_stopped(tmp_path, monkeypatch):
    c, source, rec = _waiting_room(tmp_path, monkeypatch)
    rec.start()
    assert _until(lambda: source.statuses)
    rec.stop()
    rec.join(5)
    assert not rec.is_alive() and source.closed.is_set()
    assert c.execute("SELECT record_state FROM streams").fetchone()[0] == "stopped"


def test_closing_the_source_stops_chat_downloader_from_polling():
    import pytest
    import requests

    from chatspectre.collect.recorder import ChatDownloaderSource, SourceClosed

    class Site:
        session = requests.Session()

        def close(self):
            self.session.close()

    source = ChatDownloaderSource()
    downloader = source._downloader = type("D", (), {"sessions": {"yt": Site()}, "close": lambda self: None})()
    source.close()
    with pytest.raises(SourceClosed):
        downloader.sessions["yt"].session.post("http://127.0.0.1:9/never")
