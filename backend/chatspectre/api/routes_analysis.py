"""Analysis runs, accounts, paraphrase clusters, cross-channel overlap and overall status."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..analysis.pipeline import start_run
from ..analysis.tuning import changed_settings, next_run_params
from ..config import AnalysisParams, settings
from ..db import enqueue_job, latest_run_id, run_flag_score, run_params, utcnow
from .deps import Conn, rows
from .routes_streams import LISTED_STREAM

router = APIRouter(prefix="/api", tags=["analysis"])


def _require_run(conn, run_id: int | None) -> int:
    run_id = run_id or latest_run_id(conn)
    if run_id is None:
        raise HTTPException(404, "No finished analysis run yet")
    return run_id


def _decode_reasons(items: list[dict]) -> list[dict]:
    for item in items:
        if isinstance(item.get("reasons"), str):
            item["reasons"] = json.loads(item["reasons"])
    return items


# --- Runs -------------------------------------------------------------------------------------------------


class RunIn(BaseModel):
    params: dict | None = None  # changes from the defaults; leave out to keep the latest run's settings


@router.get("/analysis/settings")
def next_run_settings(conn: Conn) -> dict:
    """The settings a new run starts with unless told otherwise: those of the latest finished run."""
    return {"run_id": latest_run_id(conn), "changed": changed_settings(asdict(next_run_params(conn)))}


@router.get("/analysis/runs")
def list_runs(conn: Conn) -> list[dict]:
    items = rows(conn.execute("SELECT * FROM analysis_runs ORDER BY run_id DESC LIMIT 50"))
    for item in items:
        item["params"] = json.loads(item["params"])
        item["changed"] = changed_settings(item["params"])
        item["summary"] = json.loads(item["summary"]) if item["summary"] else None
    return items


@router.post("/analysis/runs")
def create_run(body: RunIn, conn: Conn) -> dict:
    params = next_run_params(conn) if body.params is None else settings.analysis.merged(body.params)
    run_id = start_run(conn, params)
    enqueue_job(conn, "analyze", json.dumps({"run_id": run_id, "params": asdict(params)}))
    return {"run_id": run_id}


@router.post("/enrich")
def enrich(conn: Conn, refresh: bool = False) -> dict:
    return {"job_id": enqueue_job(conn, "enrich", json.dumps({"refresh": refresh}))}


# --- Accounts ---------------------------------------------------------------------------------------------

# An account's scores over every analysis run so far, for queries with authors as a. Only scores above 0 are stored,
# so a run an account took part in without a score counts as 0: those are the runs made since it was first seen.
SCORE_JOIN = """LEFT JOIN (SELECT author_id, MAX(score) AS high, SUM(score) AS total, COUNT(*) AS n
                           FROM score_history GROUP BY author_id) h ON h.author_id = a.author_id"""
HIGH_SCORE = "COALESCE(h.high, 0)"
SCORED_RUNS = (
    "MAX((SELECT COUNT(*) FROM score_runs r WHERE r.started_at >= COALESCE(a.first_seen, '')), COALESCE(h.n, 0))"
)
MEAN_SCORE = f"COALESCE(h.total, 0) / MAX({SCORED_RUNS}, 1)"

AUTHOR_SORTS = {
    "score": "f.score",
    "high_score": HIGH_SCORE,
    "mean_score": MEAN_SCORE,
    "msg_count": "f.msg_count",
    "iat_cv": "f.iat_cv",
    "account_age_days": "f.account_age_days",
    "channels_seen": "f.channels_seen",
    "cluster_share": "f.cluster_share",
    "rate_per_min": "f.rate_per_min",
    "burst_max": "f.burst_max",
    "total_chars": "f.total_chars",
    "fast_long_msgs": "f.fast_long_msgs",
    "self_repeats": "f.self_repeats",
    "polished_share": "f.polished_share",
}

# Numeric columns the accounts table can filter on.
AUTHOR_FILTERS = {**AUTHOR_SORTS, "replies_received": "f.replies_received", "replies_sent": "f.replies_sent"}
_COMPARISONS = {"=": "=", "!=": "!=", ">": ">", ">=": ">=", "<": "<", "<=": "<="}


def _author_filter_sql(raw: str | None) -> tuple[list[str], list]:
    """Turn the table's column filters, a JSON list of {field, operator, value}, into SQL conditions."""
    if not raw:
        return [], []
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"filters is not valid JSON: {exc}") from exc
    if not isinstance(items, list):
        raise HTTPException(422, "filters must be a list")
    where: list[str] = []
    params: list = []
    for item in items:
        col = AUTHOR_FILTERS.get(item.get("field")) if isinstance(item, dict) else None
        if col is None:
            raise HTTPException(422, f"Cannot filter on {item!r}")
        op, value = item.get("operator"), item.get("value")
        if op == "isEmpty":
            where.append(f"{col} IS NULL")
        elif op == "isNotEmpty":
            where.append(f"{col} IS NOT NULL")
        elif op == "isAnyOf":
            values = [float(v) for v in (value or []) if v not in (None, "")]
            if values:
                where.append(f"{col} IN ({', '.join('?' * len(values))})")
                params += values
        elif op in _COMPARISONS:
            if value in (None, ""):
                continue  # the user has not typed a value yet
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise HTTPException(422, f"Filter value {value!r} is not a number") from exc
            where.append(f"{col} {_COMPARISONS[op]} ?")
            params.append(number)
        else:
            raise HTTPException(422, f"Unknown filter operator {op!r}")
    return where, params


@router.get("/authors")
def list_authors(
    conn: Conn,
    run_id: int | None = None,
    flagged_only: bool = False,
    search: str | None = None,
    video_id: str | None = None,
    filters: str | None = None,
    sort: str = "score",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(0, ge=0),
    page_size: int = Query(50, ge=1, le=500),
) -> dict:
    run_id = _require_run(conn, run_id)
    flag_score = run_flag_score(conn, run_id)
    # The scope is the run, or one stream in it; the view narrows the scope with search, filters and the toggle.
    scope, scope_params = ["f.run_id = ?"], [run_id]
    if video_id:
        scope.append("f.author_id IN (SELECT author_id FROM author_stream WHERE run_id = ? AND video_id = ?)")
        scope_params += [run_id, video_id]
    where, params = list(scope), list(scope_params)
    if flagged_only:
        where.append("f.score >= ?")
        params.append(flag_score)
    if search:
        where.append("(a.display_name LIKE ? OR a.author_id = ?)")
        params += [f"%{search}%", search]
    filter_where, filter_params = _author_filter_sql(filters)
    where += filter_where
    params += filter_params
    clause = " AND ".join(where)
    sort_col = AUTHOR_SORTS.get(sort, "f.score")
    from_sql = f"FROM author_features f JOIN authors a ON a.author_id = f.author_id {SCORE_JOIN}"
    in_scope, flagged = conn.execute(
        f"SELECT COUNT(*), COUNT(*) FILTER (WHERE f.score >= ?) {from_sql} WHERE {' AND '.join(scope)}",
        [flag_score, *scope_params],
    ).fetchone()
    total, flagged_shown = conn.execute(
        f"SELECT COUNT(*), COUNT(*) FILTER (WHERE f.score >= ?) {from_sql} WHERE {clause}", [flag_score, *params]
    ).fetchone()
    items = rows(
        conn.execute(
            f"""SELECT f.*, a.display_name, a.created_at, a.subscriber_count, a.subs_hidden, a.missing,
                       {HIGH_SCORE} AS high_score, {MEAN_SCORE} AS mean_score
                {from_sql}
                WHERE {clause}
                ORDER BY {sort_col} IS NULL, {sort_col} {order}, f.author_id
                LIMIT ? OFFSET ?""",
            [*params, page_size, page * page_size],
        )
    )
    return {
        "run_id": run_id,
        "total": total,
        "flag_score": flag_score,
        "stats": {"in_scope": in_scope, "flagged": flagged, "shown": total, "flagged_shown": flagged_shown},
        "items": _decode_reasons(items),
    }


@router.get("/authors/{author_id}")
def get_author(author_id: str, conn: Conn) -> dict:
    author = conn.execute("SELECT * FROM authors WHERE author_id = ?", (author_id,)).fetchone()
    if not author:
        raise HTTPException(404, "Author not found")
    run_id = latest_run_id(conn)
    result: dict = {"author": dict(author), "run_id": run_id, "flag_score": run_flag_score(conn, run_id)}
    features = None
    if run_id is not None:
        row = conn.execute(
            "SELECT * FROM author_features WHERE run_id = ? AND author_id = ?", (run_id, author_id)
        ).fetchone()
        features = _decode_reasons([dict(row)])[0] if row else None
    result["features"] = features

    result["streams"] = rows(
        conn.execute(
            """SELECT m.video_id, s.title, s.channel_id, c.title AS channel_title, s.actual_start,
                      COUNT(*) AS n_msgs, MIN(m.offset_ms) AS first_ms, MAX(m.offset_ms) AS last_ms,
                      (SELECT MAX(offset_ms) FROM messages WHERE video_id = m.video_id) AS duration_ms
               FROM messages m JOIN streams s ON s.video_id = m.video_id JOIN channels c ON c.channel_id = s.channel_id
               WHERE m.author_id = ? GROUP BY m.video_id ORDER BY s.actual_start DESC""",
            (author_id,),
        )
    )

    # Inter-arrival histogram (log-spaced bins) to make regular posting visible.
    ts = conn.execute(
        "SELECT video_id, ts_us FROM messages WHERE author_id = ? ORDER BY video_id, ts_us", (author_id,)
    ).fetchall()
    gaps: list[float] = []
    for prev, cur in zip(ts, ts[1:]):
        if prev["video_id"] == cur["video_id"] and cur["ts_us"] > prev["ts_us"]:
            gaps.append((cur["ts_us"] - prev["ts_us"]) / 1e6)
    edges = [1, 2, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600, 1800, 3600, 1e9]
    counts, _ = np.histogram(gaps, bins=[0, *edges]) if gaps else (np.zeros(len(edges), dtype=int), None)
    result["iat_histogram"] = [
        {"upper_s": e if e < 1e9 else None, "count": int(c)} for e, c in zip(edges, counts)
    ]

    # Message length against time since the previous message: pasted text sits far above typing speed.
    params = run_params(conn, run_id)
    max_cps = float(params.get("max_typing_cps", AnalysisParams.max_typing_cps))
    long_chars = int(params.get("long_msg_chars", AnalysisParams.long_msg_chars))
    seq = conn.execute(
        "SELECT video_id, ts_us, raw_text FROM messages WHERE author_id = ? ORDER BY video_id, ts_us", (author_id,)
    ).fetchall()
    points = []
    for prev, cur in zip(seq, seq[1:]):
        gap = (cur["ts_us"] - prev["ts_us"]) / 1e6
        if prev["video_id"] != cur["video_id"] or gap <= 0:
            continue
        n = len(cur["raw_text"] or "")
        points.append(
            {"gap_s": round(gap, 2), "chars": n, "fast": n >= long_chars and n / gap > max_cps, "text": (cur["raw_text"] or "")[:120]}
        )
    result["typing"] = {"max_typing_cps": max_cps, "long_msg_chars": long_chars, "points": points}

    result["clusters"] = (
        rows(
            conn.execute(
                """SELECT cl.cluster_id, cl.exemplar_text, cl.n_authors, cl.n_streams, cl.n_channels,
                          COUNT(*) AS author_msgs
                   FROM messages m
                   JOIN cluster_members cm ON cm.text_id = m.text_id
                   JOIN clusters cl ON cl.cluster_id = cm.cluster_id AND cl.run_id = ?
                   WHERE m.author_id = ? GROUP BY cl.cluster_id ORDER BY author_msgs DESC""",
                (run_id, author_id),
            )
        )
        if run_id
        else []
    )
    result["messages"] = rows(
        conn.execute(
            """SELECT m.message_id, m.video_id, s.title AS stream_title, m.raw_text, m.ts_us, m.offset_ms,
                      EXISTS(SELECT 1 FROM mod_events e WHERE e.target_message_id = m.message_id) AS deleted
               FROM messages m JOIN streams s ON s.video_id = m.video_id
               WHERE m.author_id = ? ORDER BY m.ts_us DESC LIMIT 300""",
            (author_id,),
        )
    )
    result["moderation"] = _moderation(conn, author_id)
    result["score_history"] = dict(
        conn.execute(
            f"""SELECT {HIGH_SCORE} AS high, {MEAN_SCORE} AS mean, {SCORED_RUNS} AS runs,
                       (SELECT r.started_at FROM score_history x JOIN score_runs r ON r.run_id = x.run_id
                        WHERE x.author_id = a.author_id ORDER BY x.score DESC, x.run_id LIMIT 1) AS high_at
                FROM authors a {SCORE_JOIN} WHERE a.author_id = ?""",
            (author_id,),
        ).fetchone()
    )
    return result


def _moderation(conn, author_id: str) -> list[dict]:
    """What moderators removed from this account: single messages, or all it wrote in a stream when it was banned or
    timed out. Newest first."""
    removed = rows(
        conn.execute(
            """SELECT 'deleted' AS kind, m.video_id, s.title AS stream_title, c.channel_id, c.title AS channel_title,
                      m.message_id, m.raw_text, m.ts_us, m.offset_ms
               FROM mod_events e
               JOIN messages m ON m.message_id = e.target_message_id
               JOIN streams s ON s.video_id = m.video_id JOIN channels c ON c.channel_id = s.channel_id
               WHERE m.author_id = ?""",
            (author_id,),
        )
    )
    items = [
        {**{k: r[k] for k in ("kind", "video_id", "stream_title", "channel_id", "channel_title", "ts_us")},
         "messages": [{k: r[k] for k in ("message_id", "raw_text", "ts_us", "offset_ms")}]}
        for r in removed
    ]
    for ban in rows(
        conn.execute(
            """SELECT 'banned' AS kind, e.video_id, s.title AS stream_title, c.channel_id, c.title AS channel_title, e.ts_us
               FROM mod_events e
               JOIN streams s ON s.video_id = e.video_id JOIN channels c ON c.channel_id = s.channel_id
               WHERE e.target_author_id = ?""",
            (author_id,),
        )
    ):
        ban["messages"] = rows(
            conn.execute(
                """SELECT message_id, raw_text, ts_us, offset_ms FROM messages
                   WHERE video_id = ? AND author_id = ? AND ts_us <= ? ORDER BY ts_us""",
                (ban["video_id"], author_id, ban["ts_us"]),
            )
        )
        items.append(ban)
    return sorted(items, key=lambda i: -(i["ts_us"] or 0))


# --- Clusters ---------------------------------------------------------------------------------------------


@router.get("/clusters")
def list_clusters(
    conn: Conn,
    run_id: int | None = None,
    min_authors: int = 3,
    search: str | None = None,
    sort: Literal["n_authors", "n_messages", "n_channels", "n_streams", "size"] = "n_authors",
    page: int = Query(0, ge=0),
    page_size: int = Query(50, ge=1, le=500),
) -> dict:
    run_id = _require_run(conn, run_id)
    where, params = ["run_id = ?", "n_authors >= ?"], [run_id, min_authors]
    if search:
        where.append(
            "cluster_id IN (SELECT cm.cluster_id FROM cluster_members cm JOIN texts t ON t.text_id = cm.text_id "
            "WHERE t.norm_text LIKE ?)"
        )
        params.append(f"%{search.lower()}%")
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) FROM clusters WHERE {clause}", params).fetchone()[0]
    items = rows(
        conn.execute(
            f"SELECT * FROM clusters WHERE {clause} ORDER BY {sort} DESC, cluster_id LIMIT ? OFFSET ?",
            [*params, page_size, page * page_size],
        )
    )
    return {"run_id": run_id, "total": total, "items": items}


@router.get("/clusters/{cluster_id}")
def get_cluster(cluster_id: int, conn: Conn) -> dict:
    cluster = conn.execute("SELECT * FROM clusters WHERE cluster_id = ?", (cluster_id,)).fetchone()
    if not cluster:
        raise HTTPException(404, "Cluster not found")
    run_id = cluster["run_id"]
    variants = rows(
        conn.execute(
            """SELECT t.text_id, t.norm_text, COUNT(m.message_id) AS n_messages, COUNT(DISTINCT m.author_id) AS n_authors
               FROM cluster_members cm JOIN texts t ON t.text_id = cm.text_id
               LEFT JOIN messages m ON m.text_id = t.text_id
               WHERE cm.cluster_id = ? GROUP BY t.text_id ORDER BY n_messages DESC""",
            (cluster_id,),
        )
    )
    messages = rows(
        conn.execute(
            """SELECT m.message_id, m.author_id, a.display_name, m.video_id, s.title AS stream_title,
                      c.channel_id, c.title AS channel_title, m.raw_text, m.ts_us, m.offset_ms, f.score
               FROM cluster_members cm
               JOIN messages m ON m.text_id = cm.text_id
               JOIN authors a ON a.author_id = m.author_id
               JOIN streams s ON s.video_id = m.video_id
               JOIN channels c ON c.channel_id = s.channel_id
               LEFT JOIN author_features f ON f.author_id = m.author_id AND f.run_id = ?
               WHERE cm.cluster_id = ? ORDER BY m.ts_us LIMIT 2000""",
            (run_id, cluster_id),
        )
    )
    return {"cluster": dict(cluster), "variants": variants, "messages": messages, "flag_score": run_flag_score(conn, run_id)}


# --- Overlap ----------------------------------------------------------------------------------------------


@router.get("/overlap/channels")
def channel_overlap(conn: Conn, run_id: int | None = None, flagged_only: bool = False) -> dict:
    """Shared-author counts and Jaccard similarity for every pair of channels."""
    run_id = _require_run(conn, run_id)
    flag_clause = ""
    params: list = [run_id]
    if flagged_only:
        flag_clause = "AND x.author_id IN (SELECT author_id FROM author_features WHERE run_id = ? AND score >= ?)"
        params += [run_id, run_flag_score(conn, run_id)]
    pairs = conn.execute(
        f"""SELECT DISTINCT s.channel_id, x.author_id
            FROM author_stream x JOIN streams s ON s.video_id = x.video_id
            WHERE x.run_id = ? {flag_clause}""",
        params,
    ).fetchall()
    sets: dict[str, set[str]] = {}
    for r in pairs:
        sets.setdefault(r["channel_id"], set()).add(r["author_id"])
    channel_rows = {
        r["channel_id"]: r["title"] for r in conn.execute("SELECT channel_id, title FROM channels")
    }
    ids = sorted(sets, key=lambda c: (channel_rows.get(c) or c).lower())
    shared = [[len(sets[a] & sets[b]) for b in ids] for a in ids]
    jaccard = [
        [round(len(sets[a] & sets[b]) / max(1, len(sets[a] | sets[b])), 4) for b in ids] for a in ids
    ]
    return {
        "run_id": run_id,
        "channels": [{"channel_id": c, "title": channel_rows.get(c, c), "n_authors": len(sets[c])} for c in ids],
        "shared": shared,
        "jaccard": jaccard,
    }


@router.get("/overlap/authors")
def cross_channel_authors(
    conn: Conn, run_id: int | None = None, min_channels: int = 2, limit: int = Query(500, le=5000)
) -> dict:
    run_id = _require_run(conn, run_id)
    items = rows(
        conn.execute(
            """SELECT f.author_id, a.display_name, f.channels_seen, f.streams_seen, f.msg_count, f.score, f.reasons,
                      (SELECT GROUP_CONCAT(title, ' · ') FROM (
                          SELECT DISTINCT c.title FROM author_stream x
                          JOIN streams s ON s.video_id = x.video_id JOIN channels c ON c.channel_id = s.channel_id
                          WHERE x.run_id = f.run_id AND x.author_id = f.author_id)) AS channel_titles
               FROM author_features f JOIN authors a ON a.author_id = f.author_id
               WHERE f.run_id = ? AND f.channels_seen >= ?
               ORDER BY f.channels_seen DESC, f.score DESC LIMIT ?""",
            (run_id, min_channels, limit),
        )
    )
    return {"run_id": run_id, "flag_score": run_flag_score(conn, run_id), "items": _decode_reasons(items)}


# --- Status -----------------------------------------------------------------------------------------------


@router.get("/stats")
def stats(conn: Conn) -> dict:
    counts = conn.execute(
        f"""SELECT (SELECT COUNT(*) FROM channels) AS channels,
                  (SELECT COUNT(*) FROM streams s JOIN channels c ON c.channel_id = s.channel_id
                   WHERE s.live_status != 'none' AND {LISTED_STREAM}) AS streams,
                  (SELECT COUNT(*) FROM streams s JOIN channels c ON c.channel_id = s.channel_id
                   WHERE s.live_status = 'live' AND {LISTED_STREAM}) AS live,
                  (SELECT COUNT(*) FROM messages) AS messages,
                  (SELECT COUNT(*) FROM authors) AS authors,
                  (SELECT COUNT(*) FROM authors WHERE enriched_at IS NULL) AS authors_unenriched"""
    ).fetchone()
    beat = conn.execute("SELECT * FROM worker_heartbeat WHERE id = 1").fetchone()
    worker_alive = False
    recorders: list = []
    if beat:
        beat_at = datetime.fromisoformat(beat["beat_at"].replace("Z", "+00:00"))
        worker_alive = datetime.now(UTC) - beat_at < timedelta(seconds=20)
        recorders = json.loads(beat["recorders"]) if worker_alive else []
    quota = conn.execute("SELECT units FROM quota_usage WHERE day = ?", (utcnow()[:10],)).fetchone()
    run_id = latest_run_id(conn)
    flagged = 0
    if run_id:
        flagged = conn.execute(
            "SELECT COUNT(*) FROM author_features WHERE run_id = ? AND score >= ?",
            (run_id, run_flag_score(conn, run_id)),
        ).fetchone()[0]
    return {
        **dict(counts),
        "worker_alive": worker_alive,
        "worker_beat_at": beat["beat_at"] if beat else None,
        "recorders": recorders,
        "quota_used_today": quota[0] if quota else 0,
        "api_key_configured": bool(settings.youtube_api_key),
        "latest_run_id": run_id,
        "flagged": flagged,
        "flag_score": run_flag_score(conn, run_id),
    }


@router.get("/jobs")
def list_jobs(conn: Conn, limit: int = Query(30, le=200)) -> list[dict]:
    return rows(conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)))
