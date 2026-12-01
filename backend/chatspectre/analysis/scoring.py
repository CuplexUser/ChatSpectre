"""Explainable, rule-based scoring. Each rule that fires adds weight and a human-readable reason.

A high score means "worth a closer look", not "proven bot".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..config import AnalysisParams


@dataclass
class AuthorSignals:
    msg_count: int
    n_iats: int = 0
    iat_cv: float | None = None
    iat_median_s: float | None = None
    burst_max: int = 0
    account_age_days: float | None = None
    missing: bool = False
    cluster_share: float = 0.0
    cluster_count: int = 0
    clustered_msgs: int = 0
    topic_join_ratio: float | None = None
    topic_joins: int = 0
    channels_seen: int = 0
    mod_actions: int = 0


@dataclass
class Reason:
    rule: str
    weight: float
    detail: str


@dataclass
class ScoreResult:
    score: float
    reasons: list[Reason] = field(default_factory=list)


def score_author(s: AuthorSignals, p: AnalysisParams) -> ScoreResult:
    reasons: list[Reason] = []

    if s.iat_cv is not None and s.msg_count >= p.min_msgs_for_iat and s.iat_cv < p.regular_iat_cv:
        reasons.append(
            Reason(
                "regular_timing",
                2.0,
                f"Posts at regular intervals: IAT CV {s.iat_cv:.2f} over {s.msg_count} msgs, median {s.iat_median_s:.0f}s",
            )
        )

    if s.burst_max >= p.burst_threshold:
        reasons.append(Reason("burst", 1.0, f"{s.burst_max} messages within {p.burst_window_s}s"))

    if s.missing:
        reasons.append(Reason("missing_account", 1.5, "Channel no longer returned by the API (terminated or hidden)"))
    elif s.account_age_days is not None:
        if s.account_age_days < 7:
            reasons.append(Reason("very_young_account", 1.5, f"Account {s.account_age_days:.0f} days old when seen"))
        elif s.account_age_days < p.young_account_days:
            reasons.append(Reason("young_account", 1.0, f"Account {s.account_age_days:.0f} days old when seen"))

    # One message that happens to match the crowd ("is the stream late?") is not a pattern; require repeats.
    if s.clustered_msgs >= p.min_clustered_msgs and s.cluster_share >= 0.5:
        reasons.append(
            Reason(
                "paraphrase_heavy",
                2.0,
                f"{s.cluster_share:.0%} of messages are reworded copies shared with other accounts ({s.cluster_count} clusters)",
            )
        )
    elif s.clustered_msgs >= 2 and s.cluster_share >= 0.2:
        reasons.append(
            Reason(
                "paraphrase",
                1.0,
                f"{s.cluster_share:.0%} of messages are in paraphrase clusters ({s.cluster_count} clusters)",
            )
        )

    if (
        s.topic_join_ratio is not None
        and s.topic_joins >= p.topic_min_joins
        and s.topic_join_ratio >= p.topic_join_ratio_threshold
    ):
        reasons.append(
            Reason(
                "topic_triggered",
                1.5,
                f"Joined right after a marked topic {s.topic_joins}x ({s.topic_join_ratio:.1f}x chance)",
            )
        )

    if s.channels_seen >= p.min_channels_overlap:
        reasons.append(Reason("cross_channel", 0.75, f"Seen in {s.channels_seen} different channels"))

    if s.mod_actions > 0:
        reasons.append(Reason("moderated", 1.0, f"{s.mod_actions} messages deleted or bans by moderators"))

    return ScoreResult(score=round(sum(r.weight for r in reasons), 2), reasons=reasons)
