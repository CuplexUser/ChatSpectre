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

    # Account age
    young_account_days: int = 60

    # Topic timing
    topic_window_before_s: int = 300
    topic_window_after_s: int = 600
    topic_join_window_s: int = 120
    topic_join_ratio_threshold: float = 3.0
    topic_min_joins: int = 2

    # Cross-channel
    min_channels_overlap: int = 3

    # Scoring
    flag_score: float = 2.5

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
