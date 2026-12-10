"""What the tuning page can change, and re-scoring a finished run with other settings.

Scoring settings only feed the rules, so a run can be re-scored from its stored signals in a fraction of a second.
Feature settings change what the pipeline measures (what counts as a long message, a repost, a ring) and need a
new analysis run.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, fields

from ..config import AnalysisParams, settings
from ..db import latest_run_id, run_params
from .scoring import RULE_WEIGHTS, AuthorSignals, ScoreResult, score_author


@dataclass(frozen=True)
class Setting:
    key: str
    group: str
    label: str
    min: float
    max: float
    step: float
    help: str = ""


SCORING_SETTINGS = [
    Setting("flag_score", "Flagging", "Flag at score", 0.5, 10, 0.25, "Accounts at or above this score are flagged"),
    Setting("paste_min_msgs", "Pasting", "Pasted messages", 1, 30, 1, "Long messages faster than typing, for 'pasted'"),
    Setting("paste_heavy_msgs", "Pasting", "… for 'pasted a lot'", 1, 60, 1),
    Setting("script_min_texts", "Scripts", "Different reposted texts", 2, 10, 1, "Texts the account reposts"),
    Setting("script_min_rotations", "Scripts", "Rotating reposts", 1, 20, 1, "Copies with other lines in between"),
    Setting("script_min_ordered", "Scripts", "Steps in fixed order", 1, 20, 1, "For 'repeating script'"),
    Setting("talking_min_streams", "Talking points", "Streams with recurring lines", 2, 50, 1, "Lines it brings back"),
    Setting("talking_min_lines", "Talking points", "Recurring lines", 1, 30, 1, "Each in 3+ streams"),
    Setting("talking_min_share", "Talking points", "Share of its messages", 0, 1, 0.05),
    Setting("talking_min_msgs", "Talking points", "Recurring messages", 1, 200, 1, "Recycling is a habit"),
    Setting("talking_heavy_streams", "Talking points", "Streams for 'many'", 2, 100, 1),
    Setting("talking_heavy_lines", "Talking points", "Lines for 'many'", 1, 50, 1),
    Setting("min_clustered_msgs", "Scripts", "Paraphrased messages", 1, 20, 1, "For 'paraphrase-heavy'"),
    Setting("regular_iat_cv", "Timing", "Regularity (IAT CV) below", 0.05, 1, 0.05, "Lower means more clockwork"),
    Setting("min_msgs_for_iat", "Timing", "Messages to judge timing", 2, 50, 1),
    Setting("burst_min_chars", "Timing", "Characters in a burst", 0, 3000, 50, "Short fragments are fast typing"),
    Setting("volume_min_chars", "Volume", "Characters in one stream", 0, 10000, 100, "Supporting signal only"),
    Setting("volume_ratio", "Volume", "× the median account", 1, 100, 1),
    Setting("volume_heavy_ratio", "Volume", "× median for 'heavy volume'", 1, 200, 1),
    Setting("ignored_min_replies", "Replies", "Replies received", 1, 50, 1, "While answering none"),
    Setting("ignored_min_repliers", "Replies", "… from accounts", 1, 30, 1),
    Setting("ignored_heavy_replies", "Replies", "Replies for heavy", 1, 100, 1),
    Setting("ignored_heavy_repliers", "Replies", "… from accounts", 1, 50, 1),
    Setting("ignored_min_long_share", "Replies", "Share of long messages", 0, 1, 0.05, "Chatters answer by name"),
    Setting("converse_min_partners", "Human signs", "Replied to accounts", 1, 20, 1, "For 'converses'"),
    Setting("superchat_min", "Human signs", "Super chats paid", 1, 50, 1, "For 'pays super chats'"),
    Setting("self_correct_min", "Human signs", "Typo fixes", 1, 20, 1, "Like 'they*'"),
    Setting("manual_copy_min", "Human signs", "Hand-copy traces", 1, 30, 1, "Split passages, lost line breaks"),
    Setting("manual_copy_share", "Human signs", "… per long message", 0, 1, 0.05),
    Setting("style_min_long_msgs", "Style", "Long messages to judge", 1, 30, 1),
    Setting("polished_share", "Style", "Polished share", 0.3, 1, 0.05),
    Setting("em_dash_min_msgs", "Style", "Em-dash messages", 1, 20, 1),
    Setting("young_account_days", "Account", "Young account under (days)", 7, 730, 1, "Supporting signal only"),
    Setting("min_channels_overlap", "Account", "Channels for cross-channel", 2, 10, 1, "Supporting signal only"),
    Setting("topic_min_joins", "Account", "Topic joins", 1, 10, 1),
    Setting("topic_join_ratio_threshold", "Account", "Topic joins × chance", 1, 10, 0.5),
]

FEATURE_SETTINGS = [
    Setting("long_msg_chars", "Messages", "Long message (characters)", 20, 200, 5),
    Setting("max_typing_cps", "Messages", "Typing speed limit (chars/s)", 2, 30, 0.5),
    Setting("burst_threshold", "Messages", "Messages in a burst", 3, 30, 1),
    Setting("burst_window_s", "Messages", "Burst window (s)", 10, 300, 5),
    Setting("continuation_max_gap_s", "Messages", "Split passage gap (s)", 2, 60, 1),
    Setting("self_repeat_min_tokens", "Reposts", "Words for a repost to count", 2, 20, 1),
    Setting("self_repeat_similarity", "Reposts", "Near-copy similarity", 0.7, 1, 0.01),
    Setting("script_min_gap_s", "Reposts", "Repost gap for scripts (s)", 0, 1800, 30),
    Setting("talking_similarity", "Reposts", "Same-line similarity across streams", 0.6, 1, 0.01),
    Setting("ring_min_words", "Rings", "Words in a shared text", 2, 15, 1),
    Setting("ring_min_shared", "Rings", "Shared texts per pair", 1, 10, 1),
    Setting("ring_max_authors", "Rings", "Ignore texts posted by more than", 3, 200, 1),
    Setting("name_similarity", "Rings", "Handle similarity", 0.5, 1, 0.05),
    Setting("min_tokens", "Paraphrases", "Words for a message to count", 2, 15, 1, 'Shorter ones ("lol", "hi") are left out'),
    Setting("similarity_threshold", "Paraphrases", "Paraphrase similarity", 0.6, 0.98, 0.01),
    Setting("min_cluster_authors", "Paraphrases", "Accounts per cluster", 2, 20, 1),
    Setting("topic_join_window_s", "Topic marks", "Join window after a mark (s)", 30, 600, 10, "How soon counts as a join"),
]

RULE_HELP = {
    "copy_ring": "Posts several of the same texts as other accounts",
    "look_alike_names": "Handle resembles a ring member's (supporting)",
    "regular_timing": "Posts at clockwork intervals",
    "burst": "Many messages and much text within the burst window",
    "paraphrase_heavy": "Most messages are reworded copies shared with others",
    "paraphrase": "Some messages are reworded copies shared with others",
    "topic_triggered": "Joins right after a marked topic",
    "cross_channel": "Seen in several channels (supporting)",
    "moderated": "Messages deleted or banned by moderators",
    "pasted_heavy": "Many long messages faster than typing",
    "pasted": "Some long messages faster than typing",
    "script_cycle": "Reposts several texts in a recurring order",
    "script_rotation": "Rotates several canned messages",
    "talking_points_heavy": "Many lines brought back in many streams",
    "talking_points": "Brings the same lines back stream after stream",
    "ignores_replies_heavy": "Many replies, never answers",
    "ignores_replies": "Replies from others, never answers",
    "polished_prose": "Long messages are flawless prose",
    "em_dashes": "Em-dashes between words",
    "missing_account": "Channel since terminated or hidden",
    "heavy_volume": "Very much text in one stream (supporting)",
    "high_volume": "Much text in one stream (supporting)",
    "very_young_account": "Account under a week old (supporting)",
    "young_account": "Young account (supporting)",
    "manual_copy": "Copies by hand: split passages, lost line breaks",
    "self_corrects": "Fixes its own typos",
    "converses": "Replies to several accounts",
    "pays_superchats": "Pays for several super chats",
}


def settings_meta() -> dict:
    def describe(items: list[Setting]) -> list[dict]:
        return [s.__dict__ for s in items]

    return {
        "scoring": describe(SCORING_SETTINGS),
        "features": describe(FEATURE_SETTINGS),
        "rules": [{"rule": r, "weight": w, "help": RULE_HELP.get(r, "")} for r, w in RULE_WEIGHTS.items()],
    }


def next_run_params(conn: sqlite3.Connection) -> AnalysisParams:
    """Settings carry over from run to run: a new run keeps the latest one's until the tuning page changes them.

    Only what the tuning page shows carries over. Anything else comes from the code, where it can still be changed.
    """
    keep = {s.key for s in [*SCORING_SETTINGS, *FEATURE_SETTINGS]} | {"rule_weights"}
    latest = run_params(conn, latest_run_id(conn))
    return settings.analysis.merged({k: v for k, v in latest.items() if k in keep})


def changed_settings(params: dict) -> list[dict]:
    """Where a run's settings differ from the defaults."""
    defaults = settings.analysis
    out = []
    for s in [*SCORING_SETTINGS, *FEATURE_SETTINGS]:
        value, default = params.get(s.key), getattr(defaults, s.key)
        if value is not None and value != default:
            out.append({"key": s.key, "label": f"{s.group}: {s.label}", "value": value, "default": default})
    for rule, weight in (params.get("rule_weights") or {}).items():
        default = defaults.rule_weights.get(rule, RULE_WEIGHTS.get(rule))
        if default is not None and weight != default:
            out.append({"key": rule, "rule": rule, "label": rule, "value": weight, "default": default})
    return out


@dataclass
class StoredAuthor:
    author_id: str
    display_name: str
    saved_score: float
    signals: AuthorSignals


_SIGNAL_FIELDS = {f.name for f in fields(AuthorSignals)}
_cache: dict[int, list[StoredAuthor]] = {}


def load_signals(conn: sqlite3.Connection, run_id: int) -> list[StoredAuthor]:
    """Stored signals of every account in a run (cached: a finished run never changes)."""
    if run_id not in _cache:
        items = []
        for r in conn.execute(
            """SELECT f.author_id, COALESCE(a.display_name, f.author_id) AS name, f.score, f.signals
               FROM author_features f JOIN authors a ON a.author_id = f.author_id
               WHERE f.run_id = ? AND f.signals IS NOT NULL""",
            (run_id,),
        ):
            data = {k: v for k, v in json.loads(r["signals"]).items() if k in _SIGNAL_FIELDS}
            items.append(StoredAuthor(r["author_id"], r["name"], r["score"], AuthorSignals(**data)))
        if len(_cache) > 4:
            _cache.clear()
        _cache[run_id] = items
    return _cache[run_id]


def rescore(authors: list[StoredAuthor], params: AnalysisParams) -> list[ScoreResult]:
    return [score_author(a.signals, params) for a in authors]
