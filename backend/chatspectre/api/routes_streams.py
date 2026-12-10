from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..analysis.topic_timing import parse_description_chapters, peri_event_histogram
from ..config import settings
from ..db import latest_run_id, run_flag_score, transaction
from .deps import Conn, rows

router = APIRouter(prefix="/api", tags=["streams"])

# A channel that is no longer watched only contributes what was recorded from it. Nothing polls it either, so the
# live status of its other streams would be out of date. Needs streams as s and channels as c.
LISTED_STREAM = "(c.tracked = 1 OR s.msg_count > 0 OR s.record_state IN ('queued', 'recording', 'stopping'))"

# A message's stream time. Until a stream starts its waiting-room messages have none, so the scheduled start stands
# in for 0:00. Needs messages as m and streams as s.
STREAM_TIME = (
    "COALESCE(m.offset_ms, m.ts_us / 1000 - 1000 * CAST(strftime('%s', s.scheduled_start) AS INTEGER))"
)


class ChapterIn(BaseModel):
    start_ms: int
    label: str
    end_ms: int | None = None


def _flagged_authors_sql(conn, run_id: int | None) -> tuple[str, tuple]:
    """SQL fragment yielding the flagged author IDs of a run (empty when there is no run)."""
    if run_id is None:
        return "SELECT NULL WHERE 0", ()
    return "SELECT author_id FROM author_features WHERE run_id = ? AND score >= ?", (run_id, run_flag_score(conn, run_id))


@router.get("/streams")
def list_streams(
    conn: Conn,
    channel_id: str | None = None,
    status: str | None = None,
    include_regular_videos: bool = False,
) -> list[dict]:
    where, params = [], []
    if channel_id:
        where.append("s.channel_id = ?")
        params.append(channel_id)
    else:
        where.append(LISTED_STREAM)
    if status:
        where.append("s.live_status = ?")
        params.append(status)
    if not include_regular_videos:
        where.append("s.live_status != 'none'")
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    return rows(
        conn.execute(
            f"""SELECT s.video_id, s.channel_id, c.title AS channel_title, s.title, s.published_at, s.live_status,
                       s.scheduled_start, s.actual_start, s.actual_end, s.record_state, s.record_error,
                       s.record_mode, s.msg_count, s.updated_at
                FROM streams s JOIN channels c ON c.channel_id = s.channel_id
                {clause}
                ORDER BY CASE s.live_status WHEN 'live' THEN 0 WHEN 'upcoming' THEN 1 ELSE 2 END,
                         COALESCE(s.actual_start, s.scheduled_start, s.published_at) DESC""",
            params,
        )
    )


@router.get("/streams/{video_id}")
def get_stream(video_id: str, conn: Conn) -> dict:
    row = conn.execute(
        """SELECT s.*, c.title AS channel_title FROM streams s JOIN channels c ON c.channel_id = s.channel_id
           WHERE s.video_id = ?""",
        (video_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Stream not found")
    stream = dict(row)
    run_id = latest_run_id(conn)
    flagged_sql, flagged_params = _flagged_authors_sql(conn, run_id)
    stats = conn.execute(
        f"""SELECT COUNT(DISTINCT author_id) AS n_authors,
                   COUNT(DISTINCT author_id) FILTER (WHERE author_id IN ({flagged_sql})) AS n_flagged_authors,
                   MAX({STREAM_TIME}) AS duration_ms
            FROM messages m JOIN streams s ON s.video_id = m.video_id WHERE m.video_id = ?""",
        (*flagged_params, video_id),
    ).fetchone()
    stream.update(dict(stats))
    stream["n_mod_events"] = conn.execute(
        "SELECT COUNT(*) FROM mod_events WHERE video_id = ?", (video_id,)
    ).fetchone()[0]
    stream["chapters"] = rows(
        conn.execute("SELECT * FROM chapters WHERE video_id = ? ORDER BY start_ms", (video_id,))
    )
    stream["description_chapters"] = len(parse_description_chapters(stream.get("description")))
    return stream


@router.post("/streams/{video_id}/record")
def record(video_id: str, conn: Conn) -> dict:
    cur = conn.execute(
        """UPDATE streams SET record_state = 'queued', record_error = NULL
           WHERE video_id = ? AND record_state NOT IN ('recording', 'queued')""",
        (video_id,),
    )
    if not cur.rowcount and not conn.execute("SELECT 1 FROM streams WHERE video_id = ?", (video_id,)).fetchone():
        raise HTTPException(404, "Stream not found")
    return {"video_id": video_id, "record_state": "queued"}


@router.post("/streams/{video_id}/stop")
def stop(video_id: str, conn: Conn) -> dict:
    conn.execute(
        "UPDATE streams SET record_state = 'none' WHERE video_id = ? AND record_state = 'queued'", (video_id,)
    )
    conn.execute(
        "UPDATE streams SET record_state = 'stopping' WHERE video_id = ? AND record_state = 'recording'", (video_id,)
    )
    state = conn.execute("SELECT record_state FROM streams WHERE video_id = ?", (video_id,)).fetchone()
    if not state:
        raise HTTPException(404, "Stream not found")
    return {"video_id": video_id, "record_state": state[0]}


@router.get("/streams/{video_id}/timeline")
def timeline(video_id: str, conn: Conn, bucket_s: int = Query(60, ge=5, le=3600)) -> dict:
    run_id = latest_run_id(conn)
    flagged_sql, flagged_params = _flagged_authors_sql(conn, run_id)
    bucket_ms = bucket_s * 1000
    data = rows(
        conn.execute(
            # SQLite rounds integer division toward zero; chat from before the start needs it rounded down.
            f"""WITH timed AS (SELECT {STREAM_TIME} AS t, m.author_id
                               FROM messages m JOIN streams s ON s.video_id = m.video_id WHERE m.video_id = ?)
                SELECT (CASE WHEN t < 0 THEN (t + 1) / ? - 1 ELSE t / ? END) * ? AS t_ms,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE author_id IN ({flagged_sql})) AS flagged,
                       COUNT(DISTINCT author_id) AS authors
                FROM timed WHERE t IS NOT NULL
                GROUP BY 1 ORDER BY 1""",
            (video_id, bucket_ms, bucket_ms, bucket_ms, *flagged_params),
        )
    )
    return {"bucket_s": bucket_s, "run_id": run_id, "buckets": data}


@router.get("/streams/{video_id}/messages")
def messages(
    video_id: str,
    conn: Conn,
    after_ms: int | None = None,
    limit: int = Query(500, ge=1, le=5000),
    flagged_only: bool = False,
    author_id: str | None = None,
    order: Literal["asc", "desc"] = "asc",
) -> list[dict]:
    """Chat messages in stream order; order=desc returns the newest `limit` messages, newest first."""
    run_id = latest_run_id(conn)
    where = ["m.video_id = ?"]
    params: list = [run_id, video_id]
    if after_ms is not None:
        where.append(f"{STREAM_TIME} > ?")
        params.append(after_ms)
    if flagged_only:
        where.append("f.score >= ?")
        params.append(run_flag_score(conn, run_id))
    if author_id:
        where.append("m.author_id = ?")
        params.append(author_id)
    params.append(limit)
    return rows(
        conn.execute(
            f"""SELECT m.message_id, m.author_id, a.display_name, m.raw_text, m.ts_us,
                       {STREAM_TIME} AS offset_ms, m.msg_type,
                       f.score, EXISTS(SELECT 1 FROM mod_events e WHERE e.target_message_id = m.message_id) AS deleted
                FROM messages m
                JOIN streams s ON s.video_id = m.video_id
                JOIN authors a ON a.author_id = m.author_id
                LEFT JOIN author_features f ON f.author_id = m.author_id AND f.run_id = ?
                WHERE {' AND '.join(where)}
                ORDER BY {STREAM_TIME} {order}, m.ts_us {order} LIMIT ?""",
            params,
        )
    )


@router.get("/streams/{video_id}/peri-event")
def peri_event(video_id: str, conn: Conn, bin_s: int = Query(30, ge=5, le=300)) -> dict:
    """How many accounts post their first (join) and last (leave) message around each chapter start."""
    p = settings.analysis
    starts = [
        r[0]
        for r in conn.execute("SELECT start_ms FROM chapters WHERE video_id = ? ORDER BY start_ms", (video_id,))
        if r[0] >= p.topic_join_window_s * 1000
    ]
    presence = conn.execute(
        """SELECT MIN(offset_ms) AS first_ms, MAX(offset_ms) AS last_ms FROM messages
           WHERE video_id = ? AND offset_ms IS NOT NULL GROUP BY author_id""",
        (video_id,),
    ).fetchall()
    before, after = p.topic_window_before_s * 1000, p.topic_window_after_s * 1000
    bins, joins = peri_event_histogram([r["first_ms"] for r in presence], starts, before, after, bin_s * 1000)
    _, leaves = peri_event_histogram([r["last_ms"] for r in presence], starts, before, after, bin_s * 1000)
    return {"chapters_used": len(starts), "bin_ms": bins, "joins": joins, "leaves": leaves}


@router.get("/streams/{video_id}/chapters")
def list_chapters(video_id: str, conn: Conn) -> list[dict]:
    return rows(conn.execute("SELECT * FROM chapters WHERE video_id = ? ORDER BY start_ms", (video_id,)))


@router.post("/streams/{video_id}/chapters")
def add_chapter(video_id: str, body: ChapterIn, conn: Conn) -> dict:
    cur = conn.execute(
        "INSERT INTO chapters(video_id, start_ms, end_ms, label, source) VALUES(?, ?, ?, ?, 'manual')",
        (video_id, max(0, body.start_ms), body.end_ms, body.label.strip() or "Mark"),
    )
    return dict(conn.execute("SELECT * FROM chapters WHERE id = ?", (cur.lastrowid,)).fetchone())


@router.post("/streams/{video_id}/chapters/from-description")
def chapters_from_description(video_id: str, conn: Conn) -> list[dict]:
    row = conn.execute("SELECT description FROM streams WHERE video_id = ?", (video_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Stream not found")
    parsed = parse_description_chapters(row["description"])
    with transaction(conn):
        conn.execute("DELETE FROM chapters WHERE video_id = ? AND source = 'description'", (video_id,))
        conn.executemany(
            "INSERT INTO chapters(video_id, start_ms, label, source) VALUES(?, ?, ?, 'description')",
            [(video_id, start, label) for start, label in parsed],
        )
    return list_chapters(video_id, conn)


@router.delete("/chapters/{chapter_id}")
def delete_chapter(chapter_id: int, conn: Conn) -> dict:
    conn.execute("DELETE FROM chapters WHERE id = ?", (chapter_id,))
    return {"deleted": chapter_id}
