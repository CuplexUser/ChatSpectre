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
    # Text volume (from the account's busiest stream) and style
    stream_chars: int = 0
    stream_chars_ratio: float = 0.0  # stream_chars divided by the stream's median account
    long_msgs: int = 0
    fast_long_msgs: int = 0
    median_fast_cps: float | None = None
    repeats: int = 0
    repeated_texts: int = 0
    max_repeats: int = 0
    rotating_repeats: int = 0
    ordered_repeats: int = 0
    replies_sent: int = 0
    reply_partners: int = 0
    replies_received: int = 0
    repliers: int = 0
    continuations: int = 0  # long passages split over several chat messages
    glued_msgs: int = 0  # messages whose line breaks were lost when copied ("togetherPushing")
    polished_msgs: int = 0
    em_dash_msgs: int = 0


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

    if s.stream_chars >= 2 * p.volume_min_chars and s.stream_chars_ratio >= p.volume_heavy_ratio:
        reasons.append(
            Reason(
                "heavy_volume",
                2.0,
                f"Posted {s.stream_chars:,} characters in one stream, {s.stream_chars_ratio:.0f}x the median account",
            )
        )
    elif s.stream_chars >= p.volume_min_chars and s.stream_chars_ratio >= p.volume_ratio:
        reasons.append(
            Reason(
                "high_volume",
                1.0,
                f"Posted {s.stream_chars:,} characters in one stream, {s.stream_chars_ratio:.0f}x the median account",
            )
        )

    if s.fast_long_msgs >= p.paste_min_msgs:
        speed = f", median {s.median_fast_cps:.0f} chars/s" if s.median_fast_cps else ""
        heavy = s.fast_long_msgs >= p.paste_heavy_msgs
        reasons.append(
            Reason(
                "pasted_heavy" if heavy else "pasted",
                2.5 if heavy else 1.5,
                f"{s.fast_long_msgs} of {s.long_msgs} long messages arrived faster than typing allows "
                f"(over {p.max_typing_cps:g} chars/s since its previous message{speed})",
            )
        )

    # A person with a catchphrase reposts one line; a script cycles through several. Only the latter counts.
    if s.repeated_texts >= p.script_min_texts and s.rotating_repeats >= p.script_min_rotations:
        if s.ordered_repeats >= p.script_min_ordered:
            reasons.append(
                Reason(
                    "script_cycle",
                    3.0,
                    f"Cycles through a script: {s.repeated_texts} different messages reposted, and the same sequence "
                    f"comes back ({s.ordered_repeats} steps repeat in order)",
                )
            )
        else:
            reasons.append(
                Reason(
                    "script_rotation",
                    2.0,
                    f"Rotates {s.repeated_texts} different canned messages, reposting each after the others "
                    f"({s.rotating_repeats} reposts)",
                )
            )

    if s.replies_sent == 0 and s.msg_count >= p.min_msgs_for_iat:
        heavy = s.replies_received >= p.ignored_heavy_replies and s.repliers >= p.ignored_heavy_repliers
        if heavy or (s.replies_received >= p.ignored_min_replies and s.repliers >= p.ignored_min_repliers):
            reasons.append(
                Reason(
                    "ignores_replies",
                    2.0 if heavy else 1.0,
                    f"{s.replies_received} replies from {s.repliers} accounts, never answered any",
                )
            )

    if s.long_msgs >= p.style_min_long_msgs and s.polished_msgs / s.long_msgs >= p.polished_share:
        reasons.append(
            Reason(
                "polished_prose",
                1.0,
                f"{s.polished_msgs} of {s.long_msgs} long messages are polished prose: capitalized, punctuated, "
                "no slang, emoji or casual spelling",
            )
        )

    if s.em_dash_msgs >= p.em_dash_min_msgs:
        reasons.append(
            Reason("em_dashes", 1.0, f"{s.em_dash_msgs} messages put em-dashes between words, common in AI-written text")
        )

    # Account age says little on its own (plenty of real viewers have new accounts), so it only adds weight
    # to an account that already shows a behavior signal. A channel that has since disappeared always counts.
    if s.missing:
        reasons.append(Reason("missing_account", 1.5, "Channel no longer returned by the API (terminated or hidden)"))
    elif reasons and s.account_age_days is not None:
        if s.account_age_days < 7:
            reasons.append(Reason("very_young_account", 1.5, f"Account {s.account_age_days:.0f} days old when seen"))
        elif s.account_age_days < p.young_account_days:
            reasons.append(Reason("young_account", 1.0, f"Account {s.account_age_days:.0f} days old when seen"))

    # Copying long passages by hand from web pages leaves traces a prepared bot message doesn't have: the text is
    # cut at the 200-character limit mid-sentence and posted in parts, and lines and headings run together.
    copy_traces = s.continuations + s.glued_msgs
    if (
        reasons
        and copy_traces >= p.manual_copy_min
        and copy_traces >= p.manual_copy_share * max(s.long_msgs, 1)
    ):
        reasons.append(
            Reason(
                "manual_copy",
                -1.5,
                f"Copies text by hand: {s.continuations} passages split across messages, {s.glued_msgs} messages "
                "with line breaks lost in copying",
            )
        )

    # Holding conversations with several people is what real viewers do and scripts rarely manage.
    if reasons and s.reply_partners >= p.converse_min_partners:
        reasons.append(Reason("converses", -1.5, f"Talks with others: replied to {s.reply_partners} different accounts"))

    return ScoreResult(score=max(0.0, round(sum(r.weight for r in reasons), 2)), reasons=reasons)
