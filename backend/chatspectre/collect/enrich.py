"""Look up account creation date and subscriber counts for chat authors (1 quota unit per 50 authors)."""

from __future__ import annotations

import logging
import sqlite3

from ..db import transaction, utcnow
from .youtube_api import YouTubeApi

log = logging.getLogger(__name__)


def enrich_authors(conn: sqlite3.Connection, api: YouTubeApi, limit: int = 5000, refresh: bool = False) -> int:
    if not api.enabled:
        log.info("Skipping enrichment: no YOUTUBE_API_KEY")
        return 0
    where = "" if refresh else "WHERE enriched_at IS NULL"
    ids = [r[0] for r in conn.execute(f"SELECT author_id FROM authors {where} LIMIT ?", (limit,))]
    done = 0
    for start in range(0, len(ids), 50):
        chunk = ids[start : start + 50]
        items = {item["id"]: item for item in api.channels(chunk)}
        now = utcnow()
        with transaction(conn):
            for author_id in chunk:
                item = items.get(author_id)
                if item is None:
                    conn.execute(
                        "UPDATE authors SET missing = 1, enriched_at = ? WHERE author_id = ?", (now, author_id)
                    )
                    continue
                stats = item.get("statistics", {})
                hidden = bool(stats.get("hiddenSubscriberCount"))
                conn.execute(
                    """UPDATE authors SET created_at = ?, subscriber_count = ?, subs_hidden = ?,
                              video_count = ?, view_count = ?, missing = 0, enriched_at = ?
                       WHERE author_id = ?""",
                    (
                        item.get("snippet", {}).get("publishedAt"),
                        None if hidden else int(stats.get("subscriberCount", 0)),
                        int(hidden),
                        int(stats.get("videoCount", 0)),
                        int(stats.get("viewCount", 0)),
                        now,
                        author_id,
                    ),
                )
        done += len(chunk)
    return done
