import json

from chatspectre.api.routes_analysis import RunIn, create_run, list_runs, next_run_settings
from chatspectre.config import AnalysisParams
from chatspectre.db import utcnow


def _finished_run(conn, params):
    conn.execute("INSERT INTO analysis_runs(started_at, params, status) VALUES(?, ?, 'done')", (utcnow(), json.dumps(params)))


def _new_run(conn, body):
    run_id = create_run(body, conn)["run_id"]
    stored = json.loads(conn.execute("SELECT params FROM analysis_runs WHERE run_id = ?", (run_id,)).fetchone()[0])
    job = json.loads(conn.execute("SELECT payload FROM jobs ORDER BY id DESC LIMIT 1").fetchone()[0])
    assert job["params"] == stored
    return stored


def test_settings_carry_over_to_the_next_run(conn):
    _finished_run(conn, {"flag_score": 4.0, "rule_weights": {"copy_ring": 5}, "knn_k": 99})
    params = _new_run(conn, RunIn())
    assert params["flag_score"] == 4.0
    assert params["rule_weights"] == {"copy_ring": 5}
    assert params["knn_k"] == AnalysisParams.knn_k  # not on the tuning page, so it could never be changed back


def test_explicit_settings_replace_the_previous_runs(conn):
    _finished_run(conn, {"flag_score": 4.0, "paste_min_msgs": 9})
    params = _new_run(conn, RunIn(params={"flag_score": 3.0}))
    assert (params["flag_score"], params["paste_min_msgs"]) == (3.0, AnalysisParams.paste_min_msgs)


def test_first_run_uses_the_defaults(conn):
    assert next_run_settings(conn) == {"run_id": None, "changed": []}
    assert _new_run(conn, RunIn())["flag_score"] == AnalysisParams.flag_score


def test_a_failed_run_does_not_change_the_settings(conn):
    _finished_run(conn, {"flag_score": 4.0})
    conn.execute("INSERT INTO analysis_runs(started_at, params, status) VALUES(?, '{\"flag_score\": 9}', 'error')", (utcnow(),))
    assert _new_run(conn, RunIn())["flag_score"] == 4.0


def test_runs_say_which_settings_differ_from_the_defaults(conn):
    _finished_run(conn, {"flag_score": 4.0, "long_msg_chars": AnalysisParams.long_msg_chars, "rule_weights": {"copy_ring": 5, "burst": 1.0}})
    changed = [(c["key"], c["value"], c["default"]) for c in list_runs(conn)[0]["changed"]]
    assert changed == [("flag_score", 4.0, 2.5), ("copy_ring", 5, 3.0)]
    assert [c["key"] for c in next_run_settings(conn)["changed"]] == ["flag_score", "copy_ring"]
