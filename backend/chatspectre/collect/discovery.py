"""Find live, upcoming and past streams for tracked channels.

New video IDs come from the free RSS feed; their live status comes from videos.list (1 unit per 50 IDs).
The feed only lists the 15 newest uploads, so older streams are paged in on request from the channel's
live-streams playlist (only streams, 50 per page), or from the full uploads playlist when a channel has none.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

import feedparser
import httpx

from ..db import transaction, utcnow
from .ingest import set_missing_offsets
from .youtube_api import YouTubeApi, YouTubeApiError, parse_channel_input

log = logging.getLogger(__name__)

RSS_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"


def add_channel(conn: sqlite3.Connection, api: YouTubeApi, value: str) -> dict[str, Any]:
    ref = parse_channel_input(value)
    item = api.resolve_channel(ref)
    if not item:
        raise ValueError(f"No channel found for {value!r}")
    snippet = item.get("snippet", {})
    uploads = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    thumbs = snippet.get("thumbnails", {})
    thumb = (thumbs.get("default") or thumbs.get("medium") or {}).get("url")
    conn.execute(
        """INSERT INTO channels(channel_id, handle, title, thumbnail_url, uploads_playlist, tracked, added_at)
           VALUES(?, ?, ?, ?, ?, 1, ?)
           ON CONFLICT(channel_id) DO UPDATE SET
             handle = excluded.handle, title = excluded.title, thumbnail_url = excluded.thumbnail_url,
             uploads_playlist = excluded.uploads_playlist, tracked = 1""",
        (item["id"], snippet.get("customUrl") or ref.handle, snippet.get("title"), thumb, uploads, utcnow()),
    )
    return dict(conn.execute("SELECT * FROM channels WHERE channel_id = ?", (item["id"],)).fetchone())


def fetch_rss_video_ids(channel_id: str) -> list[str]:
    resp = httpx.get(RSS_URL.format(channel_id=channel_id), timeout=20)
    resp.raise_for_status()
    feed = feedparser.parse(resp.text)
    return [entry.get("yt_videoid") for entry in feed.entries if entry.get("yt_videoid")]


def classify_live_status(video: dict[str, Any]) -> str:
    broadcast = video.get("snippet", {}).get("liveBroadcastContent", "none")
    details = video.get("liveStreamingDetails")
    if broadcast in ("live", "upcoming"):
        return broadcast
    if details and details.get("actualEndTime"):
        return "completed"
    if details and details.get("actualStartTime"):
        return "live"
    return "none"


def upsert_videos(conn: sqlite3.Connection, channel_id: str, videos: list[dict[str, Any]]) -> int:
    now = utcnow()
    with transaction(conn):
        for video in videos:
            snippet = video.get("snippet", {})
            details = video.get("liveStreamingDetails") or {}
            conn.execute(
                """INSERT INTO streams(video_id, channel_id, title, description, published_at, live_status,
                                       scheduled_start, actual_start, actual_end, updated_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(video_id) DO UPDATE SET
                     title = excluded.title, description = excluded.description,
                     live_status = excluded.live_status, scheduled_start = excluded.scheduled_start,
                     actual_start = excluded.actual_start, actual_end = excluded.actual_end,
                     updated_at = excluded.updated_at""",
                (
                    video["id"],
                    channel_id,
                    snippet.get("title"),
                    snippet.get("description"),
                    snippet.get("publishedAt"),
                    classify_live_status(video),
                    details.get("scheduledStartTime"),
                    details.get("actualStartTime"),
                    details.get("actualEndTime"),
                    now,
                ),
            )
            set_missing_offsets(conn, video["id"], details.get("actualStartTime"))
    return len(videos)


def mark_unavailable(conn: sqlite3.Connection, ids: list[str]) -> None:
    """Flag known streams that videos.list no longer returns (deleted or made private, e.g. a cancelled
    scheduled stream). They would otherwise stay 'upcoming' or 'live' forever. A queued recording for one
    can never start, so it ends with an error."""
    now = utcnow()
    with transaction(conn):
        for video_id in ids:
            conn.execute(
                """UPDATE streams SET live_status = 'unavailable', updated_at = ?,
                     record_state = CASE WHEN record_state = 'queued' THEN 'error' ELSE record_state END,
                     record_error = CASE WHEN record_state = 'queued' THEN 'Video is no longer available'
                                         ELSE record_error END
                   WHERE video_id = ?""",
                (now, video_id),
            )


def _update_in_chunks(conn: sqlite3.Connection, api: YouTubeApi, channel_id: str, ids: list[str]) -> int:
    total = 0
    for start in range(0, len(ids), 50):
        chunk = ids[start : start + 50]
        videos = api.videos(chunk)
        total += upsert_videos(conn, channel_id, videos)
        returned = {video["id"] for video in videos}
        mark_unavailable(conn, [vid for vid in chunk if vid not in returned])
    return total


def refresh_channel(conn: sqlite3.Connection, api: YouTubeApi, channel_id: str) -> int:
    """Pick up new videos from RSS and re-check every stream that has not finished yet."""
    try:
        rss_ids = fetch_rss_video_ids(channel_id)
    except Exception as exc:  # RSS is best-effort; status re-checks still run
        log.warning("RSS fetch failed for %s: %s", channel_id, exc)
        rss_ids = []
    known = {
        row["video_id"]: row["live_status"]
        for row in conn.execute("SELECT video_id, live_status FROM streams WHERE channel_id = ?", (channel_id,))
    }
    to_check = [vid for vid in rss_ids if vid not in known]
    to_check += [vid for vid, status in known.items() if status in ("live", "upcoming")]
    to_check = list(dict.fromkeys(to_check))
    count = _update_in_chunks(conn, api, channel_id, to_check)
    conn.execute("UPDATE channels SET last_polled_at = ? WHERE channel_id = ?", (utcnow(), channel_id))
    return count


def recheck_recordings(conn: sqlite3.Connection, api: YouTubeApi) -> int:
    """Re-check streams being recorded on channels that are not watched: nothing else would notice them start or end."""
    by_channel: dict[str, list[str]] = {}
    for row in conn.execute(
        """SELECT s.channel_id, s.video_id FROM streams s JOIN channels c ON c.channel_id = s.channel_id
           WHERE c.tracked = 0 AND s.record_state IN ('queued', 'recording') AND s.live_status IN ('live', 'upcoming')"""
    ):
        by_channel.setdefault(row["channel_id"], []).append(row["video_id"])
    return sum(_update_in_chunks(conn, api, channel_id, ids) for channel_id, ids in by_channel.items())


def live_playlist_id(channel_id: str) -> str | None:
    """YouTube's automatic playlist of a channel's live streams (past, current and scheduled): UC... -> UULV..."""
    return "UULV" + channel_id[2:] if channel_id.startswith("UC") else None


_TOKEN_COLUMNS = {"live_backfill_token", "backfill_token"}


def _page_playlist(
    conn: sqlite3.Connection, api: YouTubeApi, channel_id: str, playlist_id: str, token_column: str, pages: int
) -> int:
    assert token_column in _TOKEN_COLUMNS
    token = conn.execute(f"SELECT {token_column} FROM channels WHERE channel_id = ?", (channel_id,)).fetchone()[0]
    if token == "END":
        return 0
    total = 0
    for _ in range(pages):
        ids, token = api.playlist_items(playlist_id, token)
        total += _update_in_chunks(conn, api, channel_id, ids)
        if not token:
            break
    conn.execute(f"UPDATE channels SET {token_column} = ? WHERE channel_id = ?", (token or "END", channel_id))
    return total


def backfill_channel(conn: sqlite3.Connection, api: YouTubeApi, channel_id: str, pages: int = 1) -> int:
    """Load older streams, 50 per page. Each page costs 2 quota units (playlistItems + videos)."""
    row = conn.execute(
        "SELECT uploads_playlist, live_backfill_token FROM channels WHERE channel_id = ?", (channel_id,)
    ).fetchone()
    if not row:
        raise ValueError(f"Unknown channel {channel_id}")
    live = live_playlist_id(channel_id)
    if live and row["live_backfill_token"] != "NONE":
        try:
            return _page_playlist(conn, api, channel_id, live, "live_backfill_token", pages)
        except YouTubeApiError as exc:
            if "HTTP 404" not in str(exc):
                raise
            log.info("%s has no live-streams playlist; paging through all uploads instead", channel_id)
            conn.execute("UPDATE channels SET live_backfill_token = 'NONE' WHERE channel_id = ?", (channel_id,))
    if not row["uploads_playlist"]:
        raise ValueError("Channel has no uploads playlist")
    return _page_playlist(conn, api, channel_id, row["uploads_playlist"], "backfill_token", pages)
