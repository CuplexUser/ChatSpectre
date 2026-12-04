"""Copy rings, and re-scoring a run with other settings for the tuning page."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..analysis.text_features import ring_key
from ..analysis.tuning import load_signals, rescore, settings_meta
from ..collect.ingest import normalize_text
from ..config import settings
from ..db import latest_run_id, run_flag_score, run_params
from .deps import Conn, rows

router = APIRouter(prefix="/api", tags=["tuning"])


def _run(conn, run_id: int | None) -> int:
    run_id = run_id or latest_run_id(conn)
    if run_id is None:
        raise HTTPException(404, "No finished analysis run yet")
    return run_id


# --- Copy rings -------------------------------------------------------------------------------------------


def _ring_members(conn, ring_ids: list[int], run_id: int) -> dict[int, list[dict]]:
    if not ring_ids:
        return {}
    marks = ",".join("?" * len(ring_ids))
    out: dict[int, list[dict]] = {}
    for m in rows(
        conn.execute(
            f"""SELECT rm.ring_id, rm.author_id, rm.shared_texts, rm.partners, a.display_name, a.created_at,
                       a.subscriber_count, a.missing, f.score, f.msg_count
                FROM ring_members rm JOIN authors a ON a.author_id = rm.author_id
                LEFT JOIN author_features f ON f.author_id = rm.author_id AND f.run_id = ?
                WHERE rm.ring_id IN ({marks}) ORDER BY rm.shared_texts DESC, f.score DESC""",
            [run_id, *ring_ids],
        )
    ):
        out.setdefault(m.pop("ring_id"), []).append(m)
    return out


@router.get("/rings")
def list_rings(conn: Conn, run_id: int | None = None) -> dict:
    run_id = _run(conn, run_id)
    items = rows(conn.execute("SELECT * FROM rings WHERE run_id = ? ORDER BY n_members DESC, n_texts DESC", (run_id,)))
    members = _ring_members(conn, [r["ring_id"] for r in items], run_id)
    for item in items:
        item["members"] = members.get(item["ring_id"], [])
        item["texts"] = rows(
            conn.execute(
                "SELECT text, n_authors, n_msgs FROM ring_texts WHERE ring_id = ? ORDER BY n_authors DESC, n_msgs DESC",
                (item["ring_id"],),
            )
        )
        item["channels"] = rows(
            conn.execute(
                """SELECT DISTINCT c.channel_id, c.title FROM author_stream s
                   JOIN streams st ON st.video_id = s.video_id JOIN channels c ON c.channel_id = st.channel_id
                   WHERE s.run_id = ? AND s.author_id IN (SELECT author_id FROM ring_members WHERE ring_id = ?)""",
                (run_id, item["ring_id"]),
            )
        )
    return {"run_id": run_id, "flag_score": run_flag_score(conn, run_id), "items": items}


@router.get("/authors/{author_id}/ring")
def author_ring(author_id: str, conn: Conn) -> dict | None:
    run_id = latest_run_id(conn)
    if run_id is None:
        return None
    row = conn.execute(
        """SELECT r.* FROM rings r JOIN ring_members m ON m.ring_id = r.ring_id
           WHERE r.run_id = ? AND m.author_id = ?""",
        (run_id, author_id),
    ).fetchone()
    if not row:
        return None
    ring = dict(row)
    ring["members"] = _ring_members(conn, [ring["ring_id"]], run_id).get(ring["ring_id"], [])
    params = settings.analysis.merged(run_params(conn, run_id))
    ring["min_shared"] = params.ring_min_shared
    ring["partners"] = _ring_partners(conn, author_id, ring["ring_id"], ring["members"], params.ring_min_words)
    return ring


def _ring_partners(conn, author_id: str, ring_id: int, members: list[dict], min_words: int) -> list[dict]:
    """The ring members that post the same texts as this account, with those texts, most shared first.

    The run stores which texts tie the ring together, not who posted each one, so it is worked out again from the
    members' messages.
    """

    def key(raw: str) -> str | None:
        return ring_key(normalize_text(raw), min_words)

    text_rows = conn.execute("SELECT text FROM ring_texts WHERE ring_id = ?", (ring_id,))
    ring_texts = {k: r["text"] for r in text_rows if (k := key(r["text"]))}  # key -> text as first posted
    ids = [m["author_id"] for m in members]
    if not ring_texts or not ids:
        return []
    posted: dict[str, set[str]] = defaultdict(set)  # author -> ring texts it posted
    key_of: dict[str, str | None] = {}
    for r in conn.execute(
        f"SELECT author_id, raw_text FROM messages WHERE author_id IN ({','.join('?' * len(ids))}) AND raw_text IS NOT NULL",
        ids,
    ):
        raw = r["raw_text"]
        if raw not in key_of:
            key_of[raw] = key(raw)
        if key_of[raw] in ring_texts:
            posted[r["author_id"]].add(key_of[raw])
    mine = posted.get(author_id, set())
    partners = []
    for m in members:
        shared = mine & posted.get(m["author_id"], set())
        if m["author_id"] != author_id and shared:
            partners.append({**m, "shared_with": len(shared), "texts": sorted(ring_texts[k] for k in shared)})
    return sorted(partners, key=lambda p: (-p["shared_with"], -(p["score"] or 0)))


# --- Tuning -----------------------------------------------------------------------------------------------


@router.get("/tuning")
def tuning(conn: Conn, run_id: int | None = None) -> dict:
    run_id = _run(conn, run_id)
    has_signals = conn.execute(
        "SELECT EXISTS(SELECT 1 FROM author_features WHERE run_id = ? AND signals IS NOT NULL)", (run_id,)
    ).fetchone()[0]
    return {
        "run_id": run_id,
        "has_signals": bool(has_signals),
        "run_params": asdict(settings.analysis.merged(run_params(conn, run_id))),
        "defaults": asdict(settings.analysis),
        **settings_meta(),
    }


SIGNAL_AXES = [
    "msg_count",
    "stream_chars",
    "stream_chars_ratio",
    "long_msgs",
    "fast_long_msgs",
    "burst_max",
    "burst_chars",
    "iat_cv",
    "cluster_share",
    "repeated_texts",
    "rotating_repeats",
    "ordered_repeats",
    "talking_streams",
    "talking_lines",
    "replies_received",
    "replies_sent",
    "reply_partners",
    "channels_seen",
    "account_age_days",
    "polished_msgs",
    "em_dash_msgs",
    "continuations",
    "glued_msgs",
    "self_corrections",
    "superchats",
    "talking_msgs",
    "ring_shared_texts",
]


@router.get("/tuning/signals")
def tuning_signals(conn: Conn, run_id: int | None = None) -> dict:
    """Every account's measured signals, for plotting any two against each other."""
    run_id = _run(conn, run_id)
    authors = load_signals(conn, run_id)
    return {
        "run_id": run_id,
        "axes": SIGNAL_AXES,
        "items": [
            {"author_id": a.author_id, "display_name": a.display_name, **{k: getattr(a.signals, k) for k in SIGNAL_AXES}}
            for a in authors
        ],
    }


class RescoreIn(BaseModel):
    run_id: int | None = None
    params: dict = {}
    top: int = 300


@router.post("/tuning/rescore")
def tuning_rescore(body: RescoreIn, conn: Conn) -> dict:
    run_id = _run(conn, body.run_id)
    authors = load_signals(conn, run_id)
    if not authors:
        raise HTTPException(409, "This run has no stored signals: start a new analysis run first")
    saved_flag = run_flag_score(conn, run_id)
    params = settings.analysis.merged({**run_params(conn, run_id), **body.params})
    results = rescore(authors, params)

    fired: Counter[str] = Counter()
    fired_flagged: Counter[str] = Counter()
    for res in results:
        flagged = res.score >= params.flag_score
        for reason in res.reasons:
            fired[reason.rule] += 1
            fired_flagged[reason.rule] += flagged
    flagged_now = {a.author_id for a, r in zip(authors, results) if r.score >= params.flag_score}
    flagged_before = {a.author_id for a in authors if a.saved_score >= saved_flag}

    ranked = sorted(zip(authors, results), key=lambda ar: (-ar[1].score, -ar[0].saved_score))
    shown = [
        (a, r)
        for a, r in ranked
        if r.score > 0 or a.author_id in flagged_before
    ][: body.top]

    bins = [0.0, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 15]
    hist = [0] * len(bins)
    for r in results:
        i = max(i for i, b in enumerate(bins) if r.score >= b)
        hist[i] += 1

    return {
        "run_id": run_id,
        "flag_score": params.flag_score,
        "saved_flag_score": saved_flag,
        "total": len(authors),
        "flagged": len(flagged_now),
        "saved_flagged": len(flagged_before),
        "newly_flagged": len(flagged_now - flagged_before),
        "no_longer_flagged": len(flagged_before - flagged_now),
        "scores": {a.author_id: r.score for a, r in zip(authors, results) if r.score > 0},
        "rules": [{"rule": rule, "fired": n, "flagged": fired_flagged[rule]} for rule, n in fired.most_common()],
        "histogram": [{"from": b, "count": n} for b, n in zip(bins, hist)],
        "accounts": [
            {
                "author_id": a.author_id,
                "display_name": a.display_name,
                "score": r.score,
                "saved_score": a.saved_score,
                "reasons": [asdict(x) for x in r.reasons],
            }
            for a, r in shown
        ],
    }
