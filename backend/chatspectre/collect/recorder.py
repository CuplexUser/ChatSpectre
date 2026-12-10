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
from pathlib import Path
from typing import Any, Protocol

from ..config import settings
from ..db import connect, utcnow
from .ingest import ChatMessage, ModEvent, iso_to_us, set_missing_offsets, store_batch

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
        """Yield chat items. `status` is 'upcoming' (waiting room), 'live' or 'past' (replay)."""
        ...

    def close(self) -> None:
        """Abort an iteration in progress (called from another thread)."""
        ...


class SourceClosed(Exception):
    """The chat source was closed while something was still reading from it."""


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
        if downloader is None:
            return

        def refuse(*_: Any, **__: Any) -> None:
            raise SourceClosed

        # Closing a requests session doesn't stop it from being used again, and chat-downloader hands back control
        # only when a message arrives: without this, a quiet chat is polled for as long as the worker runs.
        for site in list(downloader.sessions.values()):
            site.session.request = refuse
        downloader.close()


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
    """Records one stream on its own thread, flushing to the DB in small batches.

    An upcoming stream is recorded from its waiting room on: the chat opens well before the video. Once the stream
    goes live the recorder connects afresh, so a waiting-room session can't go stale and miss the broadcast.
    """

    MAX_LIVE_RETRIES = 20
    # YouTube sometimes answers with a one-off bot-check page ("Unable to parse initial video data"); retry past it.
    MAX_REPLAY_RETRIES = 4
    # How often to look whether a waiting room's stream has started, and the longest pause between connection attempts.
    STATUS_CHECK_S = 5.0
    MAX_WAIT_S = 300

    def __init__(self, video_id: str, source: ChatSource | None = None, db_path: Path | None = None) -> None:
        super().__init__(name=f"rec-{video_id}", daemon=True)
        self.video_id = video_id
        self.db_path = db_path
        self.source = source or ChatDownloaderSource()
        self.stop_event = threading.Event()
        self.mode = "live"
        self.inserted = 0
        self.noted = False  # a note about a problem is showing

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        conn = connect(self.db_path)
        attempts = waits = 0
        final_state, error = "done", None
        status = None
        while not self.stop_event.is_set():
            row = self._stream(conn)
            if row is None:
                log.error("Stream %s not found", self.video_id)
                conn.close()
                return
            if row["live_status"] == "unavailable" and status == "upcoming":
                final_state, error = "error", "Video is no longer available"  # canceled while in the waiting room
                break
            # Only a waiting room turns into something else; a live recording stays one when it has to reconnect.
            if status in (None, "upcoming") and row["live_status"] != status:
                status = row["live_status"]
                self.mode = "live" if status in ("live", "upcoming") else "replay"
                conn.execute(
                    "UPDATE streams SET record_state = 'recording', record_mode = ?, record_error = NULL "
                    "WHERE video_id = ? AND record_state != 'stopping'",
                    (self.mode, self.video_id),
                )
            set_missing_offsets(conn, self.video_id, row["actual_start"])
            try:
                self._consume(conn, status, iso_to_us(row["actual_start"]))
                if status == "upcoming":  # the stream started, or the waiting room closed: look again
                    waits += 1
                    self._wait_while_upcoming(conn, waits)
                    continue
                break  # stream ended or replay finished
            except Exception as exc:  # network blips, YouTube hiccups
                if status == "upcoming":  # a waiting room can open late, so this is never final
                    waits += 1
                    log.info("Recorder %s: no waiting room yet (%s: %s)", self.video_id, type(exc).__name__, exc)
                    self._note(conn, "Waiting for the chat to open")
                    self._wait_while_upcoming(conn, waits)
                    continue
                attempts += 1
                error = f"{type(exc).__name__}: {exc}"
                log.warning("Recorder %s error (attempt %d): %s", self.video_id, attempts, error)
                limit = self.MAX_LIVE_RETRIES if self.mode == "live" else self.MAX_REPLAY_RETRIES
                if attempts >= limit or type(exc).__name__ in PERMANENT_ERRORS:
                    final_state = "error"
                    break
                self._note(conn, f"retrying: {error}")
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

    def _stream(self, conn):
        return conn.execute(
            "SELECT live_status, actual_start FROM streams WHERE video_id = ?", (self.video_id,)
        ).fetchone()

    def _note(self, conn, text: str | None) -> None:
        """What the dashboard shows next to a recording that is not getting any messages."""
        conn.execute("UPDATE streams SET record_error = ? WHERE video_id = ?", (text, self.video_id))
        self.noted = text is not None

    def _still_upcoming(self, conn) -> bool:
        row = self._stream(conn)
        return row is not None and row["live_status"] == "upcoming"

    def _wait_while_upcoming(self, conn, waits: int) -> None:
        """Pause before connecting to a waiting room again, longer each time, but not past the stream's start."""
        deadline = time.monotonic() + min(self.MAX_WAIT_S, 15 * 2 ** min(waits, 5))
        while time.monotonic() < deadline and self._still_upcoming(conn):
            if self.stop_event.wait(self.STATUS_CHECK_S):
                return

    def _consume(self, conn, live_status: str, start_us: int | None) -> None:
        """Read the chat on a producer thread so flushing and stopping never wait for the next message.

        Returns when the chat ends or, in a waiting room, as soon as the stream is no longer upcoming.
        """
        items: queue.Queue = queue.Queue(maxsize=10_000)
        done = object()
        source_status = live_status if live_status in ("live", "upcoming") else "past"

        def produce() -> None:
            try:
                for item in self.source.iter_items(self.video_id, source_status):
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
        last_flush = last_check = time.monotonic()
        try:
            while not self.stop_event.is_set():
                if live_status == "upcoming" and time.monotonic() - last_check >= self.STATUS_CHECK_S:
                    last_check = time.monotonic()
                    if not self._still_upcoming(conn):
                        break
                try:
                    item = items.get(timeout=0.5)
                except queue.Empty:
                    item = None
                if item is done:
                    break
                if isinstance(item, BaseException):
                    raise item
                if item is not None:
                    if self.noted:
                        self._note(conn, None)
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
