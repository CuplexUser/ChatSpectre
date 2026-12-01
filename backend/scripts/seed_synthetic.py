"""Create a synthetic database with planted bots and optionally run the full analysis on it.

Usage (from backend/):
    uv run python scripts/seed_synthetic.py --db ../data/synthetic.db --analyze

Then point the API at it to explore the dashboard:
    CHATSPECTRE_DB=../data/synthetic.db uv run uvicorn chatspectre.api.main:app --port 8000
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from chatspectre.analysis.pipeline import run_analysis
from chatspectre.config import settings
from chatspectre.db import connect, init_db
from chatspectre.synthetic import generate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, required=True, help="Path of the SQLite file to create")
    parser.add_argument("--analyze", action="store_true", help="Run the analysis pipeline with the real model")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--humans", type=int, default=120)
    parser.add_argument("--bots", type=int, default=6)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.db.exists():
        args.db.unlink()
    conn = connect(args.db)
    init_db(conn)
    result = generate(conn, seed=args.seed, n_humans=args.humans, n_bots=args.bots)
    print(f"Seeded {len(result.channels)} channels, {len(result.streams)} streams, "
          f"{len(result.humans)} humans, {len(result.bots)} planted bots -> {args.db}")

    if args.analyze:
        run_id = run_analysis(conn, settings.analysis)
        flagged = {
            r[0]
            for r in conn.execute(
                "SELECT author_id FROM author_features WHERE run_id = ? AND score >= ?",
                (run_id, settings.analysis.flag_score),
            )
        }
        planted = set(result.bots)
        print(f"Run {run_id}: flagged {len(flagged)} accounts")
        print(f"  planted bots found: {len(flagged & planted)}/{len(planted)}")
        print(f"  false positives:    {len(flagged - planted)}")
        n_clusters = conn.execute("SELECT COUNT(*) FROM clusters WHERE run_id = ?", (run_id,)).fetchone()[0]
        print(f"  paraphrase clusters: {n_clusters}")
        raise SystemExit(0 if flagged == planted else 1)


if __name__ == "__main__":
    main()
