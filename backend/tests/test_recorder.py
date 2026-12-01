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
