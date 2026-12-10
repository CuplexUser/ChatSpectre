"""Long-running worker: polls channels, runs recorders, and executes queued jobs.

Run with `uv run chatspectre-worker`. The API only writes intent to the database; this process acts on it,
so restarting the API never interrupts a live capture.
"""

from __future__ import annotations

import json
import logging
import signal
import threading
import time

from .analysis.pipeline import run_analysis
from .collect.discovery import backfill_channel, recheck_recordings, refresh_channel
from .collect.enrich import enrich_authors
from .collect.recorder import Recorder
from .collect.youtube_api import YouTubeApi
from .config import settings
from .db import connect, init_db, utcnow
from .logs import mask_secrets

log = logging.getLogger("chatspectre.worker")

TICK_S = 2.0


class JobRunner(threading.Thread):
    """Executes jobs one at a time so heavy work (analysis) never blocks recorder supervision."""

    def __init__(self, stop: threading.Event) -> None:
        super().__init__(name="jobs", daemon=True)
        self.stop_event = stop

    def run(self) -> None:
        conn = connect()
        api = YouTubeApi(conn)
        while not self.stop_event.is_set():
            job = conn.execute("SELECT * FROM jobs WHERE state = 'pending' ORDER BY id LIMIT 1").fetchone()
            if job is None:
                self.stop_event.wait(TICK_S)
                continue
            conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (utcnow(), job["id"]))
            try:
                self._execute(conn, api, job["kind"], json.loads(job["payload"] or "{}"))
                conn.execute("UPDATE jobs SET state = 'done', finished_at = ? WHERE id = ?", (utcnow(), job["id"]))
            except Exception as exc:
                log.exception("Job %s (%s) failed", job["id"], job["kind"])
                conn.execute(
                    "UPDATE jobs SET state = 'error', error = ?, finished_at = ? WHERE id = ?",
                    (f"{type(exc).__name__}: {exc}", utcnow(), job["id"]),
                )

    def _execute(self, conn, api: YouTubeApi, kind: str, payload: dict) -> None:
        if kind == "refresh":
            ids = [payload["channel_id"]] if payload.get("channel_id") else [
                r[0] for r in conn.execute("SELECT channel_id FROM channels WHERE tracked = 1")
            ]
            for channel_id in ids:
                n = refresh_channel(conn, api, channel_id)
                log.info("Refreshed %s: %d videos checked", channel_id, n)
            if not payload.get("channel_id"):
                recheck_recordings(conn, api)
        elif kind == "backfill":
            n = backfill_channel(conn, api, payload["channel_id"], int(payload.get("pages", 1)))
            log.info("Backfilled %s: %d videos", payload["channel_id"], n)
        elif kind == "enrich":
            n = enrich_authors(conn, api, refresh=bool(payload.get("refresh")))
            log.info("Enriched %d authors", n)
        elif kind == "analyze":
            params = settings.analysis.merged(payload.get("params"))
            run_analysis(conn, params, run_id=payload.get("run_id"))
        else:
            raise ValueError(f"Unknown job kind {kind!r}")


class Supervisor:
    def __init__(self) -> None:
        self.conn = connect()
        init_db(self.conn)
        self.stop_event = threading.Event()
        self.recorders: dict[str, Recorder] = {}
        self.last_poll = 0.0

    def run(self) -> None:
        # Recordings interrupted by a previous shutdown resume where they can.
        self.conn.execute("UPDATE streams SET record_state = 'queued' WHERE record_state = 'recording'")
        self.conn.execute("UPDATE jobs SET state = 'pending' WHERE state = 'running'")
        JobRunner(self.stop_event).start()
        log.info("Worker started (db=%s, poll every %ss)", settings.db_path, settings.poll_interval_s)
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("Supervisor tick failed")
            self.stop_event.wait(TICK_S)
        for rec in self.recorders.values():
            rec.stop()
        for rec in self.recorders.values():
            rec.join(timeout=5)

    def tick(self) -> None:
        now = time.monotonic()
        if now - self.last_poll >= settings.poll_interval_s:
            self.last_poll = now
            if settings.youtube_api_key:
                pending = self.conn.execute(
                    "SELECT 1 FROM jobs WHERE kind = 'refresh' AND state IN ('pending', 'running')"
                ).fetchone()
                if not pending:
                    self.conn.execute(
                        "INSERT INTO jobs(kind, payload, created_at) VALUES('refresh', '{}', ?)", (utcnow(),)
                    )

        # Drop finished recorder threads.
        for video_id in [v for v, r in self.recorders.items() if not r.is_alive()]:
            del self.recorders[video_id]

        # Start queued recordings. An upcoming stream's chat is already open, so it is recorded from the waiting room on.
        for row in self.conn.execute(
            "SELECT video_id FROM streams WHERE record_state = 'queued' AND live_status IN ('upcoming', 'live', 'completed')"
        ).fetchall():
            if row["video_id"] not in self.recorders:
                rec = Recorder(row["video_id"])
                self.recorders[row["video_id"]] = rec
                rec.start()
                log.info("Started recorder for %s", row["video_id"])

        # Honor stop requests.
        for row in self.conn.execute("SELECT video_id FROM streams WHERE record_state = 'stopping'").fetchall():
            rec = self.recorders.get(row["video_id"])
            if rec:
                rec.stop()
            else:
                self.conn.execute("UPDATE streams SET record_state = 'stopped' WHERE video_id = ?", (row["video_id"],))

        status = [
            {"video_id": v, "mode": r.mode, "inserted": r.inserted} for v, r in self.recorders.items()
        ]
        self.conn.execute(
            """INSERT INTO worker_heartbeat(id, beat_at, recorders) VALUES(1, ?, ?)
               ON CONFLICT(id) DO UPDATE SET beat_at = excluded.beat_at, recorders = excluded.recorders""",
            (utcnow(), json.dumps(status)),
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    mask_secrets()
    supervisor = Supervisor()

    def _shutdown(*_: object) -> None:
        log.info("Shutting down…")
        supervisor.stop_event.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    if hasattr(signal, "SIGBREAK"):  # Windows: how the launcher asks a child process to stop
        signal.signal(signal.SIGBREAK, _shutdown)
    supervisor.run()


if __name__ == "__main__":
    main()
