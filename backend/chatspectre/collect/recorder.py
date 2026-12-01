"""Record a stream's chat into SQLite.

The chat source sits behind a small interface so chat-downloader can be swapped for another library
if YouTube changes break it.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from ..config import settings
from ..db import connect, utcnow
from .ingest import ChatMessage, ModEvent, store_batch

log = logging.getLogger(__name__)

MESSAGE_TYPES = {
    "text_message": "text",
    "paid_message": "superchat",
    "paid_sticker": "superchat",
    "membership_item": "membership",
}
# chat-downloader labels every removal action "ban_user" (or "deleted_message"); the action type tells them apart:
#   remove_chat_item / mark_chat_item_as_deleted      -> one message removed (target_message_id)
#   remove_chat_item_by_author / mark_chat_items_by_author_as_deleted -> all of an account's messages (author_id)
REMOVAL_TYPES = {"deleted_message", "ban_user"}
SINGLE_REMOVAL_ACTIONS = {"remove_chat_item", "mark_chat_item_as_deleted"}


# chat-downloader errors that retrying cannot fix.
PERMANENT_ERRORS = {"ChatDisabled", "NoChatReplay", "VideoUnavailable", "VideoNotFound", "LoginRequired", "VideoUnplayable"}


class ChatSource(Protocol):
    def iter_items(self, video_id: str, status: str) -> Iterator[dict[str, Any]]:
        """Yield chat items. `status` is 'live' or 'past' (replay)."""
        ...

    def close(self) -> None:
        """Abort an iteration in progress (called from another thread)."""
        ...


class ChatDownloaderSource:
    """Uses chat-downloader with the unfiltered 'live' chat (Top chat hides spam), plus compatibility patches."""

    def iter_items(self, video_id: str, status: str) -> Iterator[dict[str, Any]]:
        from chat_downloader import ChatDownloader

        from . import yt_compat

        yt_compat.apply()
        yt_compat.set_status_hint(status)
        self._downloader = ChatDownloader()
        chat = self._downloader.get_chat(
            f"https://www.youtube.com/watch?v={video_id}",
            chat_type="live",
            message_groups=["messages", "superchat", "deleted", "bans"],
        )
        yield from chat

    def close(self) -> None:
        downloader = getattr(self, "_downloader", None)
        if downloader is not None:
            downloader.close()


def _parse_iso(value: str | None) -> int | None:
    if not value:
        return None
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1_000_000)


def parse_item(item: dict[str, Any], video_id: str, start_us: int | None) -> ChatMessage | ModEvent | None:
    """Map one chat-downloader item to a message or moderation event (None for anything else)."""
    mtype = item.get("message_type", "")
    ts_us = item.get("timestamp")
    if mtype in MESSAGE_TYPES:
        author = item.get("author") or {}
        author_id = author.get("id")
        message_id = item.get("message_id")
        if not author_id or not message_id or ts_us is None:
            return None
        if item.get("time_in_seconds") is not None:
            offset_ms = int(float(item["time_in_seconds"]) * 1000)
        elif start_us is not None:
            offset_ms = int((ts_us - start_us) / 1000)
        else:
            offset_ms = None
        badges = [b.get("title", "") for b in author.get("badges") or [] if isinstance(b, dict)]
        return ChatMessage(
            message_id=message_id,
            video_id=video_id,
            author_id=author_id,
            author_name=author.get("name", ""),
            text=item.get("message") or "",
            ts_us=int(ts_us),
            offset_ms=offset_ms,
            msg_type=MESSAGE_TYPES[mtype],
            badges=badges,
        )
    if mtype in REMOVAL_TYPES:
        # Removal actions carry no timestamp; record when we saw them.
        seen_us = int(ts_us) if ts_us is not None else int(time.time() * 1_000_000)
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        author_id = item.get("author_id") or author.get("id")
        if item.get("target_message_id") and (
            mtype == "deleted_message" or item.get("action_type") in SINGLE_REMOVAL_ACTIONS or not author_id
        ):
            return ModEvent(
                video_id=video_id, kind="deleted", ts_us=seen_us, target_message_id=item["target_message_id"]
            )
        if author_id:
            return ModEvent(video_id=video_id, kind="banned", ts_us=seen_us, target_author_id=author_id)
    return None


class Recorder(threading.Thread):
    """Records one stream on its own thread, flushing to the DB in small batches."""

    MAX_LIVE_RETRIES = 20
    # YouTube sometimes answers with a one-off bot-check page ("Unable to parse initial video data"); retry past it.
    MAX_REPLAY_RETRIES = 4

    def __init__(self, video_id: str, source: ChatSource | None = None, db_path: Path | None = None) -> None:
        super().__init__(name=f"rec-{video_id}", daemon=True)
        self.video_id = video_id
        self.db_path = db_path
        self.source = source or ChatDownloaderSource()
        self.stop_event = threading.Event()
        self.mode = "live"
        self.inserted = 0

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        conn = connect(self.db_path)
        row = conn.execute(
            "SELECT live_status, actual_start FROM streams WHERE video_id = ?", (self.video_id,)
        ).fetchone()
        if row is None:
            log.error("Stream %s not found", self.video_id)
            return
        self.mode = "live" if row["live_status"] == "live" else "replay"
        start_us = _parse_iso(row["actual_start"])
        conn.execute(
            "UPDATE streams SET record_state = 'recording', record_mode = ?, record_error = NULL WHERE video_id = ?",
            (self.mode, self.video_id),
        )
        attempts = 0
        final_state, error = "done", None
        while not self.stop_event.is_set():
            try:
                self._consume(conn, start_us)
                break  # stream ended or replay finished
            except Exception as exc:  # network blips, YouTube hiccups
                attempts += 1
                error = f"{type(exc).__name__}: {exc}"
                log.warning("Recorder %s error (attempt %d): %s", self.video_id, attempts, error)
                limit = self.MAX_LIVE_RETRIES if self.mode == "live" else self.MAX_REPLAY_RETRIES
                if attempts >= limit or type(exc).__name__ in PERMANENT_ERRORS:
                    final_state = "error"
                    break
                conn.execute(
                    "UPDATE streams SET record_error = ? WHERE video_id = ?",
                    (f"retrying: {error}", self.video_id),
                )
                self.stop_event.wait(min(60, 5 * attempts))
        if self.stop_event.is_set():
            final_state = "stopped"
        conn.execute(
            "UPDATE streams SET record_state = ?, record_error = ?, updated_at = ? WHERE video_id = ?",
            (final_state, error if final_state == "error" else None, utcnow(), self.video_id),
        )
        if final_state in ("done", "stopped"):
            conn.execute(
                "INSERT INTO jobs(kind, payload, created_at) VALUES('enrich', '{}', ?)", (utcnow(),)
            )
        conn.close()
        log.info("Recorder %s finished: %s (%d new messages)", self.video_id, final_state, self.inserted)

    def _consume(self, conn, start_us: int | None) -> None:
        """Read the chat on a producer thread so flushing and stopping never wait for the next message."""
        items: queue.Queue = queue.Queue(maxsize=10_000)
        done = object()
        status = "live" if self.mode == "live" else "past"

        def produce() -> None:
            try:
                for item in self.source.iter_items(self.video_id, status):
                    items.put(item)
                    if self.stop_event.is_set():
                        break
                items.put(done)
            except BaseException as exc:  # handed to the consumer, which retries or gives up
                items.put(exc)

        producer = threading.Thread(target=produce, name=f"{self.name}-src", daemon=True)
        producer.start()
        messages: list[ChatMessage] = []
        events: list[ModEvent] = []
        last_flush = time.monotonic()
        try:
            while not self.stop_event.is_set():
                try:
                    item = items.get(timeout=0.5)
                except queue.Empty:
                    item = None
                if item is done:
                    break
                if isinstance(item, BaseException):
                    raise item
                if item is not None:
                    parsed = parse_item(item, self.video_id, start_us)
                    if isinstance(parsed, ChatMessage):
                        messages.append(parsed)
                    elif isinstance(parsed, ModEvent):
                        events.append(parsed)
                if len(messages) >= settings.batch_max or time.monotonic() - last_flush >= settings.batch_flush_s:
                    self.inserted += store_batch(conn, messages, events)
                    messages, events = [], []
                    last_flush = time.monotonic()
        finally:
            self.inserted += store_batch(conn, messages, events)
            if producer.is_alive():
                self.source.close()
