from chatspectre.collect.ingest import normalize_text, store_batch, token_count
from chatspectre.collect.recorder import ChatMessage, ModEvent, parse_item

# Shapes follow chat-downloader's YouTube output.
LIVE_TEXT = {
    "message_id": "ChwKGkNKX2",
    "message": "Check https://x.example/abc @Someone NOOOOOO",
    "message_type": "text_message",
    "action_type": "add_chat_item",
    "timestamp": 1_700_000_060_000_000,
    "author": {"name": "Viewer", "id": "UCabc", "badges": [{"title": "Member (1 year)"}]},
}
REPLAY_TEXT = {**LIVE_TEXT, "message_id": "m2", "time_in_seconds": 12.5}
DELETED = {"message_type": "deleted_message", "target_message_id": "ChwKGkNKX2", "timestamp": 1_700_000_070_000_000}
BAN = {"message_type": "ban_user", "action_type": "remove_chat_item_by_author", "author_id": "UCbad"}
# What chat-downloader emits for a single removed message (labeled ban_user, no timestamp).
REMOVED = {"message_type": "ban_user", "action_type": "remove_chat_item", "target_message_id": "m9", "message": None}


def test_normalize_text():
    assert normalize_text(LIVE_TEXT["message"]) == "check <url> @user nooo"
    assert token_count("check <url> @user nooo") == 2
    assert token_count(":face_with_tears_of_joy: :face_with_tears_of_joy:") == 0
    assert token_count("that was great :red_heart:") == 3


def test_parse_live_message_offset_from_stream_start():
    msg = parse_item(LIVE_TEXT, "vid", start_us=1_700_000_000_000_000)
    assert isinstance(msg, ChatMessage)
    assert msg.offset_ms == 60_000
    assert msg.author_id == "UCabc"
    assert msg.badges == ["Member (1 year)"]


def test_parse_replay_message_uses_time_in_seconds():
    msg = parse_item(REPLAY_TEXT, "vid", start_us=None)
    assert msg.offset_ms == 12_500


def test_parse_mod_events():
    d = parse_item(DELETED, "vid", None)
    b = parse_item(BAN, "vid", None)
    assert isinstance(d, ModEvent) and d.kind == "deleted" and d.target_message_id == "ChwKGkNKX2"
    assert isinstance(b, ModEvent) and b.kind == "banned" and b.target_author_id == "UCbad"
    r = parse_item(REMOVED, "vid", None)
    assert isinstance(r, ModEvent) and r.kind == "deleted" and r.target_message_id == "m9" and r.ts_us


def test_store_batch_is_idempotent(conn):
    conn.execute("INSERT INTO channels(channel_id, title, added_at) VALUES('UCch', 'c', 'now')")
    conn.execute("INSERT INTO streams(video_id, channel_id) VALUES('vid', 'UCch')")
    msg = parse_item(LIVE_TEXT, "vid", 1_700_000_000_000_000)
    assert store_batch(conn, [msg], []) == 1
    assert store_batch(conn, [msg], [parse_item(DELETED, "vid", None)]) == 0
    assert store_batch(conn, [], [parse_item(DELETED, "vid", None)]) == 0  # duplicate removal is ignored
    assert conn.execute("SELECT msg_count FROM streams").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM mod_events").fetchone()[0] == 1
