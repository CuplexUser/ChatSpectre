"""SQLite access: one connection per thread, WAL mode so the API and worker can share the file."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .config import settings

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    channel_id        TEXT PRIMARY KEY,
    handle            TEXT,
    title             TEXT,
    thumbnail_url     TEXT,
    uploads_playlist  TEXT,
    tracked           INTEGER NOT NULL DEFAULT 1,
    backfill_token    TEXT,             -- next page of the uploads playlist; END when done
    live_backfill_token TEXT,           -- next page of the live-streams playlist; END when done, NONE if absent
    added_at          TEXT NOT NULL,
    last_polled_at    TEXT
);

CREATE TABLE IF NOT EXISTS streams (
    video_id         TEXT PRIMARY KEY,
    channel_id       TEXT NOT NULL REFERENCES channels(channel_id) ON DELETE CASCADE,
    title            TEXT,
    description      TEXT,
    published_at     TEXT,
    live_status      TEXT NOT NULL DEFAULT 'none',   -- upcoming | live | completed | unavailable | none
    scheduled_start  TEXT,
    actual_start     TEXT,
    actual_end       TEXT,
    record_state     TEXT NOT NULL DEFAULT 'none',   -- none | queued | recording | done | error | stopped
    record_error     TEXT,
    record_mode      TEXT,                           -- live | replay
    msg_count        INTEGER NOT NULL DEFAULT 0,
    updated_at       TEXT
);
CREATE INDEX IF NOT EXISTS idx_streams_channel ON streams(channel_id);

CREATE TABLE IF NOT EXISTS authors (
    author_id         TEXT PRIMARY KEY,
    display_name      TEXT,
    first_seen        TEXT,
    created_at        TEXT,
    subscriber_count  INTEGER,
    subs_hidden       INTEGER,
    video_count       INTEGER,
    view_count        INTEGER,
    missing           INTEGER NOT NULL DEFAULT 0,   -- 1 when the Data API no longer returns the channel
    enriched_at       TEXT
);

CREATE TABLE IF NOT EXISTS texts (
    text_id      INTEGER PRIMARY KEY,
    norm_text    TEXT NOT NULL UNIQUE,
    token_count  INTEGER NOT NULL,
    embedding    BLOB
);

CREATE TABLE IF NOT EXISTS messages (
    message_id     TEXT PRIMARY KEY,
    video_id       TEXT NOT NULL REFERENCES streams(video_id) ON DELETE CASCADE,
    author_id      TEXT NOT NULL,
    text_id        INTEGER REFERENCES texts(text_id),
    raw_text       TEXT,
    ts_us          INTEGER NOT NULL,
    offset_ms      INTEGER,
    msg_type       TEXT NOT NULL DEFAULT 'text',
    author_badges  TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_video_offset ON messages(video_id, offset_ms);
CREATE INDEX IF NOT EXISTS idx_messages_author ON messages(author_id);
CREATE INDEX IF NOT EXISTS idx_messages_text ON messages(text_id);

CREATE TABLE IF NOT EXISTS mod_events (
    id                 INTEGER PRIMARY KEY,
    video_id           TEXT NOT NULL REFERENCES streams(video_id) ON DELETE CASCADE,
    ts_us              INTEGER,
    kind               TEXT NOT NULL,   -- deleted | banned | timeout
    target_message_id  TEXT,
    target_author_id   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_mod_events ON mod_events(
    video_id, kind, COALESCE(target_message_id, ''), COALESCE(target_author_id, ''));
CREATE INDEX IF NOT EXISTS idx_mod_events_author ON mod_events(target_author_id);

CREATE TABLE IF NOT EXISTS chapters (
    id        INTEGER PRIMARY KEY,
    video_id  TEXT NOT NULL REFERENCES streams(video_id) ON DELETE CASCADE,
    start_ms  INTEGER NOT NULL,
    end_ms    INTEGER,
    label     TEXT NOT NULL,
    source    TEXT NOT NULL DEFAULT 'manual'   -- manual | description
);
CREATE INDEX IF NOT EXISTS idx_chapters_video ON chapters(video_id);

CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id       INTEGER PRIMARY KEY,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    params       TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'running',   -- running | done | error
    error        TEXT,
    summary      TEXT
);

CREATE TABLE IF NOT EXISTS author_stream (
    run_id     INTEGER NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    author_id  TEXT NOT NULL,
    video_id   TEXT NOT NULL,
    first_ms   INTEGER,
    last_ms    INTEGER,
    n_msgs     INTEGER NOT NULL,
    PRIMARY KEY (run_id, author_id, video_id)
);
CREATE INDEX IF NOT EXISTS idx_author_stream_video ON author_stream(run_id, video_id);

CREATE TABLE IF NOT EXISTS clusters (
    cluster_id     INTEGER PRIMARY KEY,
    run_id         INTEGER NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    size           INTEGER NOT NULL,
    n_messages     INTEGER NOT NULL,
    n_authors      INTEGER NOT NULL,
    n_streams      INTEGER NOT NULL,
    n_channels     INTEGER NOT NULL,
    exemplar_text  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clusters_run ON clusters(run_id);

CREATE TABLE IF NOT EXISTS rings (
    ring_id     INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    n_members   INTEGER NOT NULL,
    n_texts     INTEGER NOT NULL,
    n_messages  INTEGER NOT NULL,
    n_streams   INTEGER NOT NULL,
    n_channels  INTEGER NOT NULL,
    first_ts_us INTEGER,
    last_ts_us  INTEGER
);
CREATE INDEX IF NOT EXISTS idx_rings_run ON rings(run_id);

CREATE TABLE IF NOT EXISTS ring_members (
    ring_id      INTEGER NOT NULL REFERENCES rings(ring_id) ON DELETE CASCADE,
    author_id    TEXT NOT NULL,
    shared_texts INTEGER NOT NULL,
    partners     INTEGER NOT NULL,
    PRIMARY KEY (ring_id, author_id)
);
CREATE INDEX IF NOT EXISTS idx_ring_members_author ON ring_members(author_id);

CREATE TABLE IF NOT EXISTS ring_texts (
    ring_id   INTEGER NOT NULL REFERENCES rings(ring_id) ON DELETE CASCADE,
    text      TEXT NOT NULL,
    n_authors INTEGER NOT NULL,
    n_msgs    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ring_texts_ring ON ring_texts(ring_id);

CREATE TABLE IF NOT EXISTS cluster_members (
    cluster_id  INTEGER NOT NULL REFERENCES clusters(cluster_id) ON DELETE CASCADE,
    text_id     INTEGER NOT NULL,
    PRIMARY KEY (cluster_id, text_id)
);
CREATE INDEX IF NOT EXISTS idx_cluster_members_text ON cluster_members(text_id);

CREATE TABLE IF NOT EXISTS author_features (
    run_id            INTEGER NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    author_id         TEXT NOT NULL,
    msg_count         INTEGER NOT NULL,
    rate_per_min      REAL,
    iat_median_s      REAL,
    iat_cv            REAL,
    burst_max         INTEGER,
    account_age_days  REAL,
    streams_seen      INTEGER,
    channels_seen     INTEGER,
    cluster_share     REAL,
    cluster_count     INTEGER,
    topic_join_ratio  REAL,
    topic_joins       INTEGER,
    mod_actions       INTEGER,
    total_chars       INTEGER,
    stream_chars_ratio REAL,
    long_msgs         INTEGER,
    fast_long_msgs    INTEGER,
    self_repeats      INTEGER,
    repeated_texts    INTEGER,
    rotating_repeats  INTEGER,
    ordered_repeats   INTEGER,
    max_repeats       INTEGER,
    replies_sent      INTEGER,
    reply_partners    INTEGER,
    replies_received  INTEGER,
    repliers          INTEGER,
    continuations     INTEGER,
    glued_msgs        INTEGER,
    polished_share    REAL,
    em_dash_msgs      INTEGER,
    score             REAL NOT NULL,
    reasons           TEXT NOT NULL,
    PRIMARY KEY (run_id, author_id)
);
CREATE INDEX IF NOT EXISTS idx_author_features_score ON author_features(run_id, score DESC);

-- Scores outlive their run (only the latest few runs are kept), for an account's highest and mean score.
CREATE TABLE IF NOT EXISTS score_runs (
    run_id      INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS score_history (
    author_id  TEXT NOT NULL,
    run_id     INTEGER NOT NULL,
    score      REAL NOT NULL,       -- always above 0: most accounts score nothing, and their rows are left out
    PRIMARY KEY (author_id, run_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS jobs (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,     -- record | stop | analyze | enrich | refresh | backfill
    payload      TEXT NOT NULL DEFAULT '{}',
    state        TEXT NOT NULL DEFAULT 'pending',  -- pending | running | done | error
    created_at   TEXT NOT NULL,
    started_at   TEXT,
    finished_at  TEXT,
    error        TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);

CREATE TABLE IF NOT EXISTS quota_usage (
    day    TEXT PRIMARY KEY,
    units  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS worker_heartbeat (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    beat_at     TEXT NOT NULL,
    recorders   TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def connect(path: Path | None = None) -> sqlite3.Connection:
    db_path = path or settings.db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


# Columns added after the first release, as (table, column, type). init_db adds any that an older DB lacks.
ADDED_COLUMNS = [
    ("author_features", "signals", "TEXT"),  # AuthorSignals as JSON, for re-scoring with other settings
    ("channels", "live_backfill_token", "TEXT"),
    ("author_features", "total_chars", "INTEGER"),
    ("author_features", "stream_chars_ratio", "REAL"),
    ("author_features", "long_msgs", "INTEGER"),
    ("author_features", "fast_long_msgs", "INTEGER"),
    ("author_features", "self_repeats", "INTEGER"),
    ("author_features", "polished_share", "REAL"),
    ("author_features", "em_dash_msgs", "INTEGER"),
    ("author_features", "repeated_texts", "INTEGER"),
    ("author_features", "rotating_repeats", "INTEGER"),
    ("author_features", "ordered_repeats", "INTEGER"),
    ("author_features", "max_repeats", "INTEGER"),
    ("author_features", "replies_sent", "INTEGER"),
    ("author_features", "reply_partners", "INTEGER"),
    ("author_features", "replies_received", "INTEGER"),
    ("author_features", "repliers", "INTEGER"),
    ("author_features", "continuations", "INTEGER"),
    ("author_features", "glued_msgs", "INTEGER"),
]


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for table, column, kind in ADDED_COLUMNS:
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?) ON CONFLICT(key) DO NOTHING",
        (str(SCHEMA_VERSION),),
    )
    save_scores(conn)  # of the runs made before there was a score history


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def save_scores(conn: sqlite3.Connection) -> None:
    """Copy the scores of finished runs to the history, before the runs themselves are pruned."""
    unsaved = conn.execute(
        """SELECT run_id, started_at FROM analysis_runs
           WHERE status = 'done' AND run_id NOT IN (SELECT run_id FROM score_runs)"""
    ).fetchall()
    if not unsaved:
        return
    with transaction(conn):
        for run in unsaved:
            conn.execute("INSERT OR IGNORE INTO score_runs(run_id, started_at) VALUES(?, ?)", tuple(run))
            conn.execute(
                """INSERT OR IGNORE INTO score_history(author_id, run_id, score)
                   SELECT author_id, run_id, score FROM author_features WHERE run_id = ? AND score > 0""",
                (run["run_id"],),
            )


def add_quota(conn: sqlite3.Connection, units: int) -> None:
    day = utcnow()[:10]
    conn.execute(
        "INSERT INTO quota_usage(day, units) VALUES(?, ?) "
        "ON CONFLICT(day) DO UPDATE SET units = units + excluded.units",
        (day, units),
    )


def latest_run_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        "SELECT run_id FROM analysis_runs WHERE status = 'done' ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    return row["run_id"] if row else None


def enqueue_job(conn: sqlite3.Connection, kind: str, payload: str = "{}") -> int:
    cur = conn.execute(
        "INSERT INTO jobs(kind, payload, created_at) VALUES(?, ?, ?)", (kind, payload, utcnow())
    )
    return int(cur.lastrowid)


def run_params(conn: sqlite3.Connection, run_id: int | None) -> dict:
    """The parameters an analysis run was made with, or {} when unknown."""
    if run_id is None:
        return {}
    row = conn.execute("SELECT params FROM analysis_runs WHERE run_id = ?", (run_id,)).fetchone()
    try:
        return json.loads(row["params"]) if row else {}
    except (ValueError, TypeError):
        return {}


def run_flag_score(conn: sqlite3.Connection, run_id: int | None) -> float:
    """The flag threshold an analysis run was made with (scores are only comparable within a run)."""
    default = settings.analysis.flag_score
    try:
        return float(run_params(conn, run_id).get("flag_score", default))
    except (ValueError, TypeError):
        return default
