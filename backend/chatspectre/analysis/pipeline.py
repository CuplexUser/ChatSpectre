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
from ..db import save_scores, transaction, utcnow
from .clusters import paraphrase_clusters
from .rings import find_rings
from .embeddings import Embedder, embed_missing, load_embeddings
from .features import timing_features
from ..collect.ingest import normalize_text, token_count
from .scoring import AuthorSignals, score_author
from .text_features import (
    has_em_dash,
    has_glued_lines,
    is_continuation,
    is_polished,
    is_self_correction,
    label_repeats,
    max_chars_in_window,
    MentionResolver,
    mentioned_handles,
    names_alike,
    paste_stats,
    repeat_stats,
    ring_key,
    talking_points,
)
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
    save_scores(conn)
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
        """SELECT m.author_id, m.video_id, m.ts_us, m.offset_ms, m.text_id, m.raw_text, m.author_badges, m.msg_type, s.channel_id
           FROM messages m JOIN streams s ON s.video_id = m.video_id
           ORDER BY m.video_id, m.ts_us"""
    ).fetchall()
    stream_min_ts: dict[str, int] = {}
    for r in rows:
        stream_min_ts.setdefault(r["video_id"], r["ts_us"])

    times: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))  # author -> video -> secs
    offsets: dict[tuple[str, str], list[int]] = defaultdict(list)  # (author, video) -> offset ms
    author_texts: dict[str, list[int]] = defaultdict(list)
    stream_texts: dict[str, list[tuple[str, int]]] = defaultdict(list)  # author -> (video, text_id), for talking points
    text_authors: dict[int, set[str]] = defaultdict(set)
    text_streams: dict[int, set[str]] = defaultdict(set)
    stream_channel: dict[str, str] = {}
    first_ts: dict[str, int] = {}
    stream_duration: dict[str, int] = defaultdict(int)
    # (time s, text, text_id if long enough to judge repeats) per author per stream, in posting order.
    posts: dict[str, dict[str, list[tuple[float, str, int | None]]]] = defaultdict(lambda: defaultdict(list))
    polished: dict[str, int] = defaultdict(int)
    superchats: dict[str, int] = defaultdict(int)
    em_dashes: dict[str, int] = defaultdict(int)
    text_tokens: dict[int, int] = {}
    key_of_text: dict[int, str | None] = {}
    key_authors: dict[str, set[str]] = defaultdict(set)
    key_original: dict[str, str] = {}
    key_msgs: list[tuple[str, str, str, int]] = []  # (key, author, video, ts_us) for ring statistics
    # Replies: an @handle in a message that belongs to another account in the data.
    handle_owner = {
        r["display_name"].lstrip("@").lower(): r["author_id"]
        for r in conn.execute("SELECT author_id, display_name FROM authors WHERE display_name IS NOT NULL")
    }
    handle_of = {author_id: handle for handle, author_id in handle_owner.items()}
    mentions = MentionResolver(handle_owner)
    current_video = None
    # Channels' own accounts post links, welcomes and thank-yous on repeat; they are not scored.
    owners = {r[0] for r in conn.execute("SELECT channel_id FROM channels")}
    replies_sent: dict[str, int] = defaultdict(int)
    reply_partners: dict[str, set[str]] = defaultdict(set)
    replies_received: dict[str, int] = defaultdict(int)
    repliers: dict[str, set[str]] = defaultdict(set)

    for r in rows:
        author, video = r["author_id"], r["video_id"]
        if video != current_video:
            current_video = video
            mentions.new_stream()
        if r["author_badges"] and '"Owner"' in r["author_badges"]:
            owners.add(author)
        times[author][video].append(r["ts_us"] / 1e6)
        off = r["offset_ms"] if r["offset_ms"] is not None else (r["ts_us"] - stream_min_ts[video]) // 1000
        offsets[(author, video)].append(off)
        stream_duration[video] = max(stream_duration[video], off)
        stream_channel[video] = r["channel_id"]
        if author not in first_ts or r["ts_us"] < first_ts[author]:
            first_ts[author] = r["ts_us"]
        raw = r["raw_text"] or ""
        superchats[author] += r["msg_type"] == "superchat"
        if len(raw) >= p.long_msg_chars and is_polished(raw):
            polished[author] += 1
        if has_em_dash(raw):
            em_dashes[author] += 1
        if "@" in raw:
            targets = {mentions.resolve(h) for h in mentioned_handles(raw)} - {None, author}
            if targets:
                replies_sent[author] += 1
                reply_partners[author] |= targets
                for target in targets:
                    replies_received[target] += 1
                    repliers[target].add(author)
        judged_tid = None
        if r["text_id"] is not None:
            tid = r["text_id"]
            if tid not in text_tokens:
                text_tokens[tid] = token_count(normalize_text(raw))
            if text_tokens[tid] >= p.self_repeat_min_tokens:
                judged_tid = tid
            if tid not in key_of_text:
                key_of_text[tid] = ring_key(normalize_text(raw), p.ring_min_words)
            if (key := key_of_text[tid]) is not None:
                key_authors[key].add(author)
                key_original.setdefault(key, raw)
                key_msgs.append((key, author, video, r["ts_us"]))
            author_texts[author].append(r["text_id"])
            stream_texts[author].append((video, r["text_id"]))
            text_authors[r["text_id"]].add(author)
            text_streams[r["text_id"]].add(video)
        posts[author][video].append((r["ts_us"] / 1e6, raw, judged_tid))
        mentions.spoke(handle_of.get(author), author)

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

    # 7. Repeats, paste speed and volume. Reposts of the account's own earlier text are labeled first, so that
    # a catchphrase posted 20 times neither counts as 20 pastes nor as 20 messages' worth of writing.
    # A long passage split over several messages counts as one paste, judged by its first part.
    repeat_input: dict[str, list[list[tuple[float, int | None]]]] = {}
    paste_input: dict[str, list[list[tuple[float, int, bool]]]] = {}
    chars: dict[tuple[str, str], int] = defaultdict(int)  # characters of distinct text per (author, stream)
    continuations: dict[str, int] = defaultdict(int)
    glued: dict[str, int] = defaultdict(int)
    burst_chars: dict[str, int] = defaultdict(int)
    corrections: dict[str, int] = defaultdict(int)
    for author, per_video in posts.items():
        repeat_input[author], paste_input[author] = [], []
        for video, msgs in per_video.items():
            labels = label_repeats([tid for _, _, tid in msgs], vector_of, p.self_repeat_similarity)
            seen: set[int] = set()
            stream_msgs = []
            for i, ((t, raw, _), label) in enumerate(zip(msgs, labels)):
                is_copy = label is not None and label in seen
                if label is not None:
                    seen.add(label)
                continued = i > 0 and is_continuation(msgs[i - 1][1], msgs[i - 1][0], raw, t, p.continuation_max_gap_s)
                corrections[author] += is_self_correction(raw, msgs[i - 1][0] if i else None, t)
                if not is_copy:
                    chars[(author, video)] += len(raw)
                    continuations[author] += continued
                    glued[author] += has_glued_lines(raw)
                stream_msgs.append((t, len(raw), not is_copy and not continued))
            repeat_input[author].append([(t, label) for (t, _, _), label in zip(msgs, labels)])
            burst_chars[author] = max(
                burst_chars[author], max_chars_in_window([(t, len(raw)) for t, raw, _ in msgs], p.burst_window_s, p.burst_threshold)
            )
            paste_input[author].append(stream_msgs)

    stream_author_chars: dict[str, list[int]] = defaultdict(list)
    for (_, video), n in chars.items():
        stream_author_chars[video].append(n)
    stream_median_chars = {v: max(float(np.median(ns)), 1.0) for v, ns in stream_author_chars.items()}

    # 8. Copy rings: accounts posting several of the same distinct texts.
    names = {
        r["author_id"]: r["display_name"] or r["author_id"]
        for r in conn.execute("SELECT author_id, display_name FROM authors")
    }
    rings = find_rings(key_authors, p.ring_min_shared, p.ring_max_authors)
    ring_of: dict[str, int] = {}
    ring_info: dict[str, tuple[list[str], int, list[str]]] = {}  # author -> (partner names, shared, alike names)
    msgs_by_key: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for key, author, video, ts in key_msgs:
        msgs_by_key[key].append((author, video, ts))
    with transaction(conn):
        for ring in rings:
            ring_msgs = [m for k in ring.keys for m in msgs_by_key[k] if m[0] in ring.members]
            videos = {v for _, v, _ in ring_msgs}
            cur = conn.execute(
                """INSERT INTO rings(run_id, n_members, n_texts, n_messages, n_streams, n_channels, first_ts_us, last_ts_us)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    len(ring.members),
                    len(ring.keys),
                    len(ring_msgs),
                    len(videos),
                    len({stream_channel[v] for v in videos}),
                    min((t for _, _, t in ring_msgs), default=None),
                    max((t for _, _, t in ring_msgs), default=None),
                ),
            )
            ring_id = int(cur.lastrowid)
            for member in ring.members:
                partners = sorted(ring.partners[member], key=lambda a: names[a].lower())
                alike = [names[a] for a in partners if names_alike(names[member], names[a], p.name_similarity)]
                ring_of[member] = ring_id
                ring_info[member] = ([names[a] for a in partners], len(ring.shared[member]), alike)
            conn.executemany(
                "INSERT INTO ring_members(ring_id, author_id, shared_texts, partners) VALUES(?, ?, ?, ?)",
                [(ring_id, m, len(ring.shared[m]), len(ring.partners[m])) for m in ring.members],
            )
            text_rows = []
            for key in ring.keys:
                in_ring = [m for m in msgs_by_key[key] if m[0] in ring.members]
                text_rows.append((ring_id, key_original[key], len({a for a, _, _ in in_ring}), len(in_ring)))
            conn.executemany(
                "INSERT INTO ring_texts(ring_id, text, n_authors, n_msgs) VALUES(?, ?, ?, ?)", text_rows
            )

    # 9. Features and scores.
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
        ps = paste_stats(paste_input[author], p.long_msg_chars, p.max_typing_cps)
        rs = repeat_stats(repeat_input[author], p.script_min_gap_s)
        n_polished = polished.get(author, 0)
        tp = talking_points(stream_texts[author], vector_of, p.talking_similarity) if len(per_stream) > 1 else None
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
            repeats=rs.repeats,
            repeated_texts=rs.repeated_texts,
            max_repeats=rs.max_repeats,
            rotating_repeats=rs.rotating_repeats,
            ordered_repeats=rs.ordered_repeats,
            talking_msgs=tp.msgs if tp else 0,
            talking_streams=tp.streams if tp else 0,
            talking_lines=tp.lines if tp else 0,
            replies_sent=replies_sent.get(author, 0),
            reply_partners=len(reply_partners.get(author, ())),
            replies_received=replies_received.get(author, 0),
            repliers=len(repliers.get(author, ())),
            continuations=continuations.get(author, 0),
            glued_msgs=glued.get(author, 0),
            polished_msgs=n_polished,
            em_dash_msgs=em_dashes.get(author, 0),
            burst_chars=burst_chars.get(author, 0),
            self_corrections=corrections.get(author, 0),
            superchats=superchats.get(author, 0),
            ring_id=ring_of.get(author),
            ring_partners=ring_info[author][0] if author in ring_info else [],
            ring_shared_texts=ring_info[author][1] if author in ring_info else 0,
            alike_names=ring_info[author][2] if author in ring_info else [],
            channel_owner=author in owners,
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
                rs.repeats,
                n_polished / ps.long_msgs if ps.long_msgs else None,
                signals.em_dash_msgs,
                rs.repeated_texts,
                rs.rotating_repeats,
                rs.ordered_repeats,
                rs.max_repeats,
                signals.replies_sent,
                signals.reply_partners,
                signals.replies_received,
                signals.repliers,
                signals.continuations,
                signals.glued_msgs,
                result.score,
                json.dumps([asdict(r) for r in result.reasons]),
                json.dumps(asdict(signals)),
            )
        )
    with transaction(conn):
        conn.executemany(
            """INSERT INTO author_features(run_id, author_id, msg_count, rate_per_min, iat_median_s, iat_cv,
                   burst_max, account_age_days, streams_seen, channels_seen, cluster_share, cluster_count,
                   topic_join_ratio, topic_joins, mod_actions, total_chars, stream_chars_ratio, long_msgs,
                   fast_long_msgs, self_repeats, polished_share, em_dash_msgs, repeated_texts, rotating_repeats,
                   ordered_repeats, max_repeats, replies_sent, reply_partners, replies_received, repliers,
                   continuations, glued_msgs, score, reasons, signals)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            feature_rows,
        )

    return {
        "messages": len(rows),
        "authors": len(times),
        "streams": len(stream_channel),
        "texts_embedded": n_embedded,
        "clusters": n_clusters,
        "rings": len(rings),
        "flagged": flagged,
        "streams_with_chapters": len(contexts),
    }
