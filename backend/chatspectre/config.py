"""Runtime configuration, loaded from the repo-root .env file and environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value else default


@dataclass(frozen=True)
class AnalysisParams:
    """Tunable thresholds for one analysis run. Every field can be overridden per run."""

    # Paraphrase clustering
    min_tokens: int = 4
    similarity_threshold: float = 0.82
    knn_k: int = 15
    min_cluster_authors: int = 3
    max_component_size: int = 400
    min_clustered_msgs: int = 3  # an account needs this many clustered messages for "paraphrase-heavy"

    # Timing features
    min_msgs_for_iat: int = 8
    regular_iat_cv: float = 0.25
    burst_window_s: int = 60
    burst_threshold: int = 8
    burst_min_chars: int = 400  # ...and this many characters in the window: rapid one-word fragments are typing

    # Volume and pasting
    long_msg_chars: int = 80  # a "long" message, for paste speed and writing style
    max_typing_cps: float = 8.0  # ~95 words/min; a long message arriving faster than this was not typed live
    paste_min_msgs: int = 3
    paste_heavy_msgs: int = 8
    volume_min_chars: int = 1500  # characters in one stream before volume counts at all
    volume_ratio: float = 10.0  # ... and this many times the stream's median account
    volume_heavy_ratio: float = 25.0
    # Repeats: only messages of this many words count, and near-identical texts count as one
    self_repeat_min_tokens: int = 6
    self_repeat_similarity: float = 0.9
    script_min_texts: int = 3  # different texts that must be reposted before it looks like a script
    script_min_rotations: int = 3  # copies posted with other script lines in between (A..B..A)
    script_min_ordered: int = 3  # recurring steps between script lines (A->B again), i.e. a fixed order
    script_min_gap_s: int = 180  # a copy only counts toward a script if it comes back after this long
    # Talking points: the same lines, exact or reworded, brought back in stream after stream
    talking_similarity: float = 0.8  # embedding cosine for two texts to count as the same line
    talking_min_streams: int = 8  # streams in which one of its recurring lines turns up
    talking_min_lines: int = 3  # distinct lines that each come back in 3 or more streams
    talking_min_share: float = 0.4  # ...and recurring lines are this share of all its messages
    talking_min_msgs: int = 30  # ...and this many messages: recycling is a habit, not a point made now and then
    talking_heavy_streams: int = 15
    talking_heavy_lines: int = 5

    # Conversation
    ignored_min_replies: int = 5  # replies received from others...
    ignored_min_repliers: int = 3  # ...by this many accounts, while answering none
    ignored_heavy_replies: int = 15
    ignored_heavy_repliers: int = 8
    converse_min_partners: int = 3  # replying to this many different accounts lowers the score
    ignored_min_long_share: float = 0.3  # "ignores replies" only for accounts that mostly post long messages
    self_correct_min: int = 2  # typo fixes like "they*" right after a message lower the score
    superchat_min: int = 3  # paying for this many super chats lowers the score

    # Copying by hand (lowers the score): passages split over messages, lines run together
    continuation_max_gap_s: int = 10
    manual_copy_min: int = 4  # split passages + messages with lost line breaks...
    manual_copy_share: float = 0.3  # ...relative to long messages: typical of the account, not occasional

    # Writing style
    style_min_long_msgs: int = 5
    polished_share: float = 0.8
    em_dash_min_msgs: int = 2

    # Account age (only counted alongside a behavior signal)
    young_account_days: int = 60

    # Topic timing
    topic_window_before_s: int = 300
    topic_window_after_s: int = 600
    topic_join_window_s: int = 120
    topic_join_ratio_threshold: float = 3.0
    topic_min_joins: int = 2

    # Cross-channel
    min_channels_overlap: int = 3

    # Copy rings: accounts posting several of the same distinct texts
    ring_min_words: int = 4  # a shared text needs this many words (emoji don't count)
    ring_min_shared: int = 2  # distinct texts two accounts must share to be linked
    ring_max_authors: int = 25  # texts posted by more accounts than this are crowd phrases
    name_similarity: float = 0.75  # how alike two handles must be (after dropping "-f6z1o" style suffixes)

    # Scoring
    flag_score: float = 2.5
    # Weight per rule, overriding the defaults in scoring.RULE_WEIGHTS; 0 switches a rule off
    rule_weights: dict = field(default_factory=dict)

    def merged(self, overrides: dict | None) -> "AnalysisParams":
        if not overrides:
            return self
        known = {k: v for k, v in overrides.items() if k in self.__dataclass_fields__}
        return AnalysisParams(**{**self.__dict__, **known})


@dataclass(frozen=True)
class Settings:
    youtube_api_key: str = field(default_factory=lambda: os.getenv("YOUTUBE_API_KEY", ""))
    db_path: Path = field(
        default_factory=lambda: Path(os.getenv("CHATSPECTRE_DB", str(REPO_ROOT / "data" / "chatspectre.db")))
    )
    poll_interval_s: int = field(default_factory=lambda: _env_int("CHATSPECTRE_POLL_INTERVAL_S", 300))
    embedding_model: str = field(
        default_factory=lambda: os.getenv("CHATSPECTRE_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    )
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    batch_flush_s: float = field(default_factory=lambda: _env_float("CHATSPECTRE_BATCH_FLUSH_S", 2.0))
    batch_max: int = 200
    analysis: AnalysisParams = field(default_factory=AnalysisParams)


settings = Settings()
