from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..collect.discovery import add_channel
from ..collect.youtube_api import YouTubeApi, YouTubeApiError
from ..db import enqueue_job
from .deps import Conn, rows

router = APIRouter(prefix="/api/channels", tags=["channels"])


class ChannelIn(BaseModel):
    value: str


class ChannelPatch(BaseModel):
    tracked: bool


class BackfillIn(BaseModel):
    pages: int = 1


@router.get("")
def list_channels(conn: Conn) -> list[dict]:
    return rows(
        conn.execute(
            """SELECT c.*,
                      COUNT(s.video_id) FILTER (WHERE s.live_status != 'none') AS n_streams,
                      COUNT(s.video_id) FILTER (WHERE s.live_status = 'live') AS n_live,
                      COUNT(s.video_id) FILTER (WHERE s.live_status = 'upcoming') AS n_upcoming,
                      COUNT(s.video_id) FILTER (WHERE s.msg_count > 0) AS n_recorded,
                      COALESCE(SUM(s.msg_count), 0) AS n_messages
               FROM channels c LEFT JOIN streams s ON s.channel_id = c.channel_id
               GROUP BY c.channel_id ORDER BY c.title COLLATE NOCASE"""
        )
    )


@router.post("")
def create_channel(body: ChannelIn, conn: Conn) -> dict:
    api = YouTubeApi(conn)
    try:
        channel = add_channel(conn, api, body.value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except YouTubeApiError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        api.close()
    enqueue_job(conn, "refresh", json.dumps({"channel_id": channel["channel_id"]}))
    # The RSS feed only has the newest 15 uploads; load the 50 most recent streams straight away.
    enqueue_job(conn, "backfill", json.dumps({"channel_id": channel["channel_id"], "pages": 1}))
    return channel


@router.patch("/{channel_id}")
def update_channel(channel_id: str, body: ChannelPatch, conn: Conn) -> dict:
    conn.execute("UPDATE channels SET tracked = ? WHERE channel_id = ?", (int(body.tracked), channel_id))
    row = conn.execute("SELECT * FROM channels WHERE channel_id = ?", (channel_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Channel not found")
    return dict(row)


@router.delete("/{channel_id}")
def delete_channel(channel_id: str, conn: Conn) -> dict:
    active = conn.execute(
        "SELECT COUNT(*) FROM streams WHERE channel_id = ? AND record_state IN ('queued', 'recording', 'stopping')",
        (channel_id,),
    ).fetchone()[0]
    if active:
        raise HTTPException(409, "Stop the channel's active recordings first")
    conn.execute("DELETE FROM channels WHERE channel_id = ?", (channel_id,))
    return {"deleted": channel_id}


@router.post("/{channel_id}/refresh")
def refresh(channel_id: str, conn: Conn) -> dict:
    job_id = enqueue_job(conn, "refresh", json.dumps({"channel_id": channel_id}))
    return {"job_id": job_id}


@router.post("/{channel_id}/backfill")
def backfill(channel_id: str, body: BackfillIn, conn: Conn) -> dict:
    job_id = enqueue_job(conn, "backfill", json.dumps({"channel_id": channel_id, "pages": max(1, min(body.pages, 20))}))
    return {"job_id": job_id}
