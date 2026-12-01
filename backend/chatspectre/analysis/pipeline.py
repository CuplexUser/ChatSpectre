"""One analysis run: embeddings -> paraphrase clusters -> presence -> features -> topic timing -> scores."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime

import numpy as np

from ..config import AnalysisParams, settings
from ..db import transaction, utcnow
from .clusters import paraphrase_clusters
from .embeddings import Embedder, embed_missing, load_embeddings
from .features import timing_features
from ..collect.ingest import normalize_text, token_count
from .scoring import AuthorSignals, score_author
from .text_features import has_em_dash, is_polished, paste_stats, self_repeats
from .topic_timing import joins_after_chapter, topic_context, topic_join_ratio

log = logging.getLogger(__name__)

KEEP_RUNS = 5


def _iso_to_epoch_s(value: str | None) -> float | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def start_run(conn: sqlite3.Connection, params: AnalysisParams) -> int:
    cur = conn.execute(
        "INSERT INTO analysis_runs(started_at, params, status) VALUES(?, ?, 'running')",
        (utcnow(), json.dumps(asdict(params))),
    )
    return int(cur.lastrowid)


def run_analysis(
    conn: sqlite3.Connection,
    params: AnalysisParams | None = None,
    embedder: Embedder | None = None,
    run_id: int | None = None,
) -> int:
    params = params or settings.analysis
    if run_id is None:
        run_id = start_run(conn, params)
    try:
        summary = _run(conn, run_id, params, embedder)
    except Exception as exc:
        log.exception("Analysis run %d failed", run_id)
        conn.execute(
            "UPDATE analysis_runs SET status = 'error', error = ?, finished_at = ? WHERE run_id = ?",
            (f"{type(exc).__name__}: {exc}", utcnow(), run_id),
        )
        raise
    conn.execute(
        "UPDATE analysis_runs SET status = 'done', finished_at = ?, summary = ? WHERE run_id = ?",
        (utcnow(), json.dumps(summary), run_id),
    )
    _prune_old_runs(conn)
    return run_id


def _prune_old_runs(conn: sqlite3.Connection) -> None:
    conn.execute(
        """DELETE FROM analysis_runs WHERE status = 'done' AND run_id NOT IN (
               SELECT run_id FROM analysis_runs WHERE status = 'done' ORDER BY run_id DESC LIMIT ?)""",
        (KEEP_RUNS,),
    )


def _run(conn: sqlite3.Connection, run_id: int, p: AnalysisParams, embedder: Embedder | None) -> dict:
    # 1. Embeddings for any new texts.
    n_embedded = embed_missing(conn, p.min_tokens, embedder)

    # 2. Load messages once.
    rows = conn.execute(
        """SELECT m.author_id, m.video_id, m.ts_us, m.offset_ms, m.text_id, m.raw_text, s.channel_id
           FROM messages m JOIN streams s ON s.video_id = m.video_id
           ORDER BY m.video_id, m.ts_us"""
    ).fetchall()
    stream_min_ts: dict[str, int] = {}
    for r in rows:
        stream_min_ts.setdefault(r["video_id"], r["ts_us"])

    times: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))  # author -> video -> secs
    offsets: dict[tuple[str, str], list[int]] = defaultdict(list)  # (author, video) -> offset ms
    author_texts: dict[str, list[int]] = defaultdict(list)
    text_authors: dict[int, set[str]] = defaultdict(set)
    text_streams: dict[int, set[str]] = defaultdict(set)
    stream_channel: dict[str, str] = {}
    first_ts: dict[str, int] = {}
    stream_duration: dict[str, int] = defaultdict(int)
    # (time s, length) per author per stream, for paste speed; characters per (author, stream) for volume.
    sized: dict[str, dict[str, list[tuple[float, int]]]] = defaultdict(lambda: defaultdict(list))
    chars: dict[tuple[str, str], int] = defaultdict(int)
    repeat_candidates: dict[str, list[int]] = defaultdict(list)  # author -> long-enough text_ids in order
    polished: dict[str, int] = defaultdict(int)
    em_dashes: dict[str, int] = defaultdict(int)
    text_tokens: dict[int, int] = {}

    for r in rows:
        author, video = r["author_id"], r["video_id"]
        times[author][video].append(r["ts_us"] / 1e6)
        off = r["offset_ms"] if r["offset_ms"] is not None else (r["ts_us"] - stream_min_ts[video]) // 1000
        offsets[(author, video)].append(off)
        stream_duration[video] = max(stream_duration[video], off)
        stream_channel[video] = r["channel_id"]
        if author not in first_ts or r["ts_us"] < first_ts[author]:
            first_ts[author] = r["ts_us"]
        raw = r["raw_text"] or ""
        sized[author][video].append((r["ts_us"] / 1e6, len(raw)))
        chars[(author, video)] += len(raw)
        if len(raw) >= p.long_msg_chars and is_polished(raw):
            polished[author] += 1
        if has_em_dash(raw):
            em_dashes[author] += 1
        if r["text_id"] is not None:
            tid = r["text_id"]
            if tid not in text_tokens:
                text_tokens[tid] = token_count(normalize_text(raw))
            if text_tokens[tid] >= p.self_repeat_min_tokens:
                repeat_candidates[author].append(tid)
            author_texts[author].append(r["text_id"])
            text_authors[r["text_id"]].add(author)
            text_streams[r["text_id"]].add(video)

    # 3. Paraphrase clusters, kept only when several distinct accounts share them.
    text_ids, mat = load_embeddings(conn, p.min_tokens)
    vector_of = {int(t): mat[i] for i, t in enumerate(text_ids)}
    present = np.array([tid in text_authors for tid in text_ids], dtype=bool)
    text_ids, mat = text_ids[present], mat[present]
    groups = [text_ids[idx] for idx in paraphrase_clusters(mat, p.similarity_threshold, p.knn_k, p.max_component_size)]
    # An exact copy posted by many accounts is a cluster too, even though it is a single text.
    grouped = {int(t) for g in groups for t in g}
    eligible = {int(t) for t in text_ids}
    groups += [
        np.array([tid])
        for tid, authors in text_authors.items()
        if tid not in grouped and tid in eligible and len(authors) >= p.min_cluster_authors
    ]
    text_msg_count: dict[int, int] = defaultdict(int)
    for tids_of_author in author_texts.values():
        for t in tids_of_author:
            text_msg_count[t] += 1
    text_cluster: dict[int, int] = {}
    n_clusters = 0
    with transaction(conn):
        for group in groups:
            tids = [int(t) for t in group]
            authors = set().union(*(text_authors[t] for t in tids))
            if len(authors) < p.min_cluster_authors:
                continue
            streams = set().union(*(text_streams[t] for t in tids))
            channels = {stream_channel[v] for v in streams}
            n_messages = sum(text_msg_count[t] for t in tids)
            exemplar_tid = max(tids, key=lambda t: len(text_authors[t]))
            exemplar = conn.execute("SELECT norm_text FROM texts WHERE text_id = ?", (exemplar_tid,)).fetchone()[0]
            cur = conn.execute(
                """INSERT INTO clusters(run_id, size, n_messages, n_authors, n_streams, n_channels, exemplar_text)
                   VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (run_id, len(tids), n_messages, len(authors), len(streams), len(channels), exemplar),
            )
            cluster_id = int(cur.lastrowid)
            conn.executemany(
                "INSERT INTO cluster_members(cluster_id, text_id) VALUES(?, ?)", [(cluster_id, t) for t in tids]
            )
            for t in tids:
                text_cluster[t] = cluster_id
            n_clusters += 1

    # 4. Presence per author per stream.
    with transaction(conn):
        conn.executemany(
            "INSERT INTO author_stream(run_id, author_id, video_id, first_ms, last_ms, n_msgs) VALUES(?, ?, ?, ?, ?, ?)",
            [(run_id, a, v, min(o), max(o), len(o)) for (a, v), o in offsets.items()],
        )

    # 5. Topic context per stream from chapters.
    join_window_ms = p.topic_join_window_s * 1000
    chapter_starts: dict[str, list[int]] = defaultdict(list)
    for r in conn.execute("SELECT video_id, start_ms FROM chapters"):
        chapter_starts[r["video_id"]].append(r["start_ms"])
    contexts = {
        v: ctx
        for v, starts in chapter_starts.items()
        if (ctx := topic_context(starts, stream_duration.get(v, 0), join_window_ms)) is not None
    }

    # 6. Account metadata and moderation.
    meta = {
        r["author_id"]: r
        for r in conn.execute("SELECT author_id, created_at, missing, enriched_at FROM authors")
    }
    mod_counts: dict[str, int] = defaultdict(int)
    for r in conn.execute(
        """SELECT COALESCE(e.target_author_id, m.author_id) AS author_id, COUNT(*) AS n
           FROM mod_events e LEFT JOIN messages m ON m.message_id = e.target_message_id
           GROUP BY 1"""
    ):
        if r["author_id"]:
            mod_counts[r["author_id"]] = r["n"]

    # 7. Volume relative to each stream's typical account.
    stream_author_chars: dict[str, list[int]] = defaultdict(list)
    for (_, video), n in chars.items():
        stream_author_chars[video].append(n)
    stream_median_chars = {v: max(float(np.median(ns)), 1.0) for v, ns in stream_author_chars.items()}

    # 8. Features and scores.
    feature_rows = []
    flagged = 0
    for author, per_stream in times.items():
        tf = timing_features(list(per_stream.values()), p.burst_window_s)
        clustered = [text_cluster[t] for t in author_texts[author] if t in text_cluster]
        n_text = len(author_texts[author])
        cluster_share = len(clustered) / n_text if n_text else 0.0
        observations = [
            (joins_after_chapter(min(offsets[(author, v)]), contexts[v], join_window_ms), contexts[v].coverage)
            for v in per_stream
            if v in contexts
        ]
        ratio, joins = topic_join_ratio(observations)
        m = meta.get(author)
        age = None
        created = _iso_to_epoch_s(m["created_at"]) if m else None
        if created is not None:
            age = max(0.0, (first_ts[author] / 1e6 - created) / 86400)
        busiest = max(per_stream, key=lambda v: chars[(author, v)])
        stream_chars = chars[(author, busiest)]
        ps = paste_stats(list(sized[author].values()), p.long_msg_chars, p.max_typing_cps)
        n_polished = polished.get(author, 0)
        signals = AuthorSignals(
            msg_count=tf.msg_count,
            n_iats=tf.n_iats,
            iat_cv=tf.iat_cv,
            iat_median_s=tf.iat_median_s,
            burst_max=tf.burst_max,
            account_age_days=age,
            missing=bool(m and m["missing"]),
            cluster_share=cluster_share,
            cluster_count=len(set(clustered)),
            clustered_msgs=len(clustered),
            topic_join_ratio=ratio,
            topic_joins=joins,
            channels_seen=len({stream_channel[v] for v in per_stream}),
            mod_actions=mod_counts.get(author, 0),
            stream_chars=stream_chars,
            stream_chars_ratio=stream_chars / stream_median_chars[busiest],
            long_msgs=ps.long_msgs,
            fast_long_msgs=ps.fast_long_msgs,
            median_fast_cps=ps.median_fast_cps,
            self_repeats=self_repeats(repeat_candidates.get(author, []), vector_of, p.self_repeat_similarity),
            polished_msgs=n_polished,
            em_dash_msgs=em_dashes.get(author, 0),
        )
        result = score_author(signals, p)
        if result.score >= p.flag_score:
            flagged += 1
        feature_rows.append(
            (
                run_id,
                author,
                tf.msg_count,
                tf.rate_per_min,
                tf.iat_median_s,
                tf.iat_cv,
                tf.burst_max,
                age,
                len(per_stream),
                signals.channels_seen,
                cluster_share,
                signals.cluster_count,
                ratio,
                joins,
                signals.mod_actions,
                sum(chars[(author, v)] for v in per_stream),
                signals.stream_chars_ratio,
                ps.long_msgs,
                ps.fast_long_msgs,
                signals.self_repeats,
                n_polished / ps.long_msgs if ps.long_msgs else None,
                signals.em_dash_msgs,
                result.score,
                json.dumps([asdict(r) for r in result.reasons]),
            )
        )
    with transaction(conn):
        conn.executemany(
            """INSERT INTO author_features(run_id, author_id, msg_count, rate_per_min, iat_median_s, iat_cv,
                   burst_max, account_age_days, streams_seen, channels_seen, cluster_share, cluster_count,
                   topic_join_ratio, topic_joins, mod_actions, total_chars, stream_chars_ratio, long_msgs,
                   fast_long_msgs, self_repeats, polished_share, em_dash_msgs, score, reasons)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            feature_rows,
        )

    return {
        "messages": len(rows),
        "authors": len(times),
        "streams": len(stream_channel),
        "texts_embedded": n_embedded,
        "clusters": n_clusters,
        "flagged": flagged,
        "streams_with_chapters": len(contexts),
    }
