from chatspectre.analysis.pipeline import run_analysis
from chatspectre.config import AnalysisParams
from chatspectre.synthetic import generate


def test_pipeline_flags_exactly_the_planted_bots(conn, embedder):
    result = generate(conn, seed=7)
    # The hashing embedder is cruder than a sentence model, so use a lower similarity threshold.
    params = AnalysisParams(similarity_threshold=0.6)
    run_id = run_analysis(conn, params, embedder=embedder)
    flagged = {
        r[0]
        for r in conn.execute(
            "SELECT author_id FROM author_features WHERE run_id = ? AND score >= ?", (run_id, params.flag_score)
        )
    }
    assert flagged == set(result.bots)

    clusters = conn.execute("SELECT n_authors, n_channels FROM clusters WHERE run_id = ?", (run_id,)).fetchall()
    assert clusters, "campaign paraphrases should form clusters"
    assert max(c["n_channels"] for c in clusters) == len(result.channels)

    reasons = conn.execute(
        "SELECT reasons FROM author_features WHERE run_id = ? AND author_id = ?", (run_id, result.bots[0])
    ).fetchone()[0]
    for rule in ("regular_timing", "paraphrase_heavy", "topic_triggered", "young_account"):
        assert rule in reasons


def test_rerun_keeps_previous_run_and_marks_done(conn, embedder):
    generate(conn, seed=3, n_humans=30, n_bots=3)
    first = run_analysis(conn, AnalysisParams(similarity_threshold=0.6), embedder=embedder)
    second = run_analysis(conn, AnalysisParams(similarity_threshold=0.6), embedder=embedder)
    statuses = dict(conn.execute("SELECT run_id, status FROM analysis_runs").fetchall())
    assert statuses == {first: "done", second: "done"}
