"""Turn raw chat items into rows. Shared by the live recorder, replay downloads and the synthetic seeder."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from ..db import transaction, utcnow

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MENTION_RE = re.compile(r"@[\w.\-]+")
_SPACE_RE = re.compile(r"\s+")
_REPEAT_RE = re.compile(r"(.)\1{3,}")
_TOKEN_RE = re.compile(r"[a-z0-9']+")
_SHORTCODE_RE = re.compile(r":[a-z0-9_+\-]+:")  # emoji as chat-downloader renders them, e.g. :face_with_tears_of_joy:


def normalize_text(text: str) -> str:
    """Lowercase, mask URLs and @mentions, squash runs of the same character and whitespace."""
    text = text.lower()
    text = _URL_RE.sub("<url>", text)
    text = _MENTION_RE.sub("@user", text)
    text = _REPEAT_RE.sub(r"\1\1\1", text)
    return _SPACE_RE.sub(" ", text).strip()


def token_count(norm_text: str) -> int:
    """Words in the text, not counting emoji shortcodes, URLs or mentions (so emoji-only lines stay short)."""
    text = _SHORTCODE_RE.sub(" ", norm_text).replace("<url>", " ").replace("@user", " ")
    return len(_TOKEN_RE.findall(text))


def iso_to_us(value: str | None) -> int | None:
    """An ISO timestamp from the Data API in microseconds since the epoch."""
    if not value:
        return None
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1_000_000)


def set_missing_offsets(conn: sqlite3.Connection, video_id: str, actual_start: str | None) -> None:
    """Give messages from before the stream started their place on its timeline, as negative stream times.

    Chat opens before the video does, and until it starts nobody knows when "0:00" is, so those are stored without one.
    """
    start_us = iso_to_us(actual_start)
    if start_us is not None:
        conn.execute(
            "UPDATE messages SET offset_ms = (ts_us - ?) / 1000 WHERE video_id = ? AND offset_ms IS NULL",
            (start_us, video_id),
        )


@dataclass
class ChatMessage:
    message_id: str
    video_id: str
    author_id: str
    author_name: str
    text: str
    ts_us: int
    offset_ms: int | None
    msg_type: str = "text"
    badges: list[str] = field(default_factory=list)


@dataclass
class ModEvent:
    video_id: str
    kind: str  # deleted | banned | timeout
    ts_us: int | None
    target_message_id: str | None = None
    target_author_id: str | None = None


def store_batch(conn: sqlite3.Connection, messages: list[ChatMessage], events: list[ModEvent]) -> int:
    """Insert a batch idempotently. Returns how many messages were new."""
    if not messages and not events:
        return 0
    inserted_by_video: dict[str, int] = {}
    now = utcnow()
    with transaction(conn):
        for msg in messages:
            norm = normalize_text(msg.text)
            text_id = None
            if norm:
                text_id = conn.execute(
                    """INSERT INTO texts(norm_text, token_count) VALUES(?, ?)
                       ON CONFLICT(norm_text) DO UPDATE SET norm_text = excluded.norm_text
                       RETURNING text_id""",
                    (norm, token_count(norm)),
                ).fetchone()[0]
            conn.execute(
                """INSERT INTO authors(author_id, display_name, first_seen) VALUES(?, ?, ?)
                   ON CONFLICT(author_id) DO UPDATE SET display_name = excluded.display_name""",
                (msg.author_id, msg.author_name, now),
            )
            cur = conn.execute(
                """INSERT OR IGNORE INTO messages(message_id, video_id, author_id, text_id, raw_text, ts_us,
                                                  offset_ms, msg_type, author_badges)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    msg.message_id,
                    msg.video_id,
                    msg.author_id,
                    text_id,
                    msg.text,
                    msg.ts_us,
                    msg.offset_ms,
                    msg.msg_type,
                    json.dumps(msg.badges) if msg.badges else None,
                ),
            )
            if cur.rowcount:
                inserted_by_video[msg.video_id] = inserted_by_video.get(msg.video_id, 0) + 1
        for ev in events:
            conn.execute(
                """INSERT OR IGNORE INTO mod_events(video_id, ts_us, kind, target_message_id, target_author_id)
                   VALUES(?, ?, ?, ?, ?)""",
                (ev.video_id, ev.ts_us, ev.kind, ev.target_message_id, ev.target_author_id),
            )
        for video_id, n in inserted_by_video.items():
            conn.execute(
                "UPDATE streams SET msg_count = msg_count + ?, updated_at = ? WHERE video_id = ?",
                (n, now, video_id),
            )
    return sum(inserted_by_video.values())
