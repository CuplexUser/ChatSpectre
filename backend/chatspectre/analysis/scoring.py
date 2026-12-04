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
    talking_msgs: int = 0  # messages whose line, exact or reworded, also turns up in other streams
    talking_streams: int = 0
    talking_lines: int = 0  # distinct lines that come back in 3 or more streams
    replies_sent: int = 0
    reply_partners: int = 0
    replies_received: int = 0
    repliers: int = 0
    continuations: int = 0  # long passages split over several chat messages
    glued_msgs: int = 0  # messages whose line breaks were lost when copied ("togetherPushing")
    polished_msgs: int = 0
    em_dash_msgs: int = 0
    burst_chars: int = 0  # most characters posted within the burst window
    self_corrections: int = 0  # typo fixes like "they*" right after a message
    superchats: int = 0  # paid messages
    # Copy ring: other accounts posting several of the same distinct texts
    ring_id: int | None = None
    ring_partners: list[str] = field(default_factory=list)  # their display names
    ring_shared_texts: int = 0
    alike_names: list[str] = field(default_factory=list)  # partners whose handle resembles this one
    channel_owner: bool = False  # a channel's own account: its canned links and welcomes are not a bot's


# Default weight per rule. Negative rules make a real person more likely. AnalysisParams.rule_weights overrides
# any of them; a weight of 0 switches the rule off.
RULE_WEIGHTS: dict[str, float] = {
    "copy_ring": 3.0,
    "look_alike_names": 1.0,
    "regular_timing": 2.0,
    "burst": 1.0,
    "paraphrase_heavy": 2.0,
    "paraphrase": 1.0,
    "topic_triggered": 1.5,
    "cross_channel": 0.75,
    "moderated": 1.0,
    "pasted_heavy": 2.5,
    "pasted": 1.5,
    "script_cycle": 3.0,
    "script_rotation": 2.0,
    "talking_points_heavy": 2.0,
    "talking_points": 1.0,
    "ignores_replies_heavy": 2.0,
    "ignores_replies": 1.0,
    "polished_prose": 1.0,
    "em_dashes": 1.0,
    "missing_account": 1.5,
    "heavy_volume": 2.0,
    "high_volume": 1.0,
    "very_young_account": 1.5,
    "young_account": 1.0,
    "manual_copy": -1.5,
    "self_corrects": -1.5,
    "converses": -1.5,
    "pays_superchats": -1.0,
}

# Rules that only describe how much, where, how new or what a name looks like: they add weight only to an account
# that already shows some other behavior. Plenty of real viewers are prolific, new, or follow a genre across channels.
SUPPORTING_RULES = {"heavy_volume", "high_volume", "cross_channel", "very_young_account", "young_account", "look_alike_names"}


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
    if s.channel_owner:
        return ScoreResult(score=0.0, reasons=[Reason("channel_owner", 0.0, "The channel's own account: not scored")])

    reasons: list[Reason] = []

    def add(rule: str, detail: str, weight_rule: str | None = None) -> None:
        key = weight_rule or rule
        weight = p.rule_weights.get(key, RULE_WEIGHTS[key])
        if weight:
            reasons.append(Reason(rule, float(weight), detail))

    def behavior() -> bool:
        return any(r.weight > 0 and r.rule not in SUPPORTING_RULES for r in reasons)

    if s.ring_partners and s.ring_shared_texts >= p.ring_min_shared:
        names = ", ".join(s.ring_partners[:3])
        if len(s.ring_partners) > 3:
            names += f" and {len(s.ring_partners) - 3} more"
        plural = "s" if len(s.ring_partners) > 1 else ""
        add(
            "copy_ring",
            f"Posts {s.ring_shared_texts} of the same texts as {len(s.ring_partners)} other account{plural}: {names}",
        )

    if s.iat_cv is not None and s.msg_count >= p.min_msgs_for_iat and s.iat_cv < p.regular_iat_cv:
        add(
            "regular_timing",
            f"Posts at regular intervals: IAT CV {s.iat_cv:.2f} over {s.msg_count} msgs, median {s.iat_median_s:.0f}s",
        )

    # Many quick one-word fragments are just fast typing; a burst needs real text in it.
    if s.burst_max >= p.burst_threshold and s.burst_chars >= p.burst_min_chars:
        add("burst", f"{s.burst_max} messages and {s.burst_chars:,} characters within {p.burst_window_s}s")

    # One message that happens to match the crowd ("is the stream late?") is not a pattern; require repeats.
    if s.clustered_msgs >= p.min_clustered_msgs and s.cluster_share >= 0.5:
        add(
            "paraphrase_heavy",
            f"{s.cluster_share:.0%} of messages are reworded copies shared with other accounts "
            f"({s.cluster_count} clusters)",
        )
    elif s.clustered_msgs >= 2 and s.cluster_share >= 0.2:
        add("paraphrase", f"{s.cluster_share:.0%} of messages are in paraphrase clusters ({s.cluster_count} clusters)")

    if (
        s.topic_join_ratio is not None
        and s.topic_joins >= p.topic_min_joins
        and s.topic_join_ratio >= p.topic_join_ratio_threshold
    ):
        add("topic_triggered", f"Joined right after a marked topic {s.topic_joins}x ({s.topic_join_ratio:.1f}x chance)")

    if s.mod_actions > 0:
        add("moderated", f"{s.mod_actions} messages deleted or bans by moderators")

    if s.fast_long_msgs >= p.paste_min_msgs:
        speed = f", median {s.median_fast_cps:.0f} chars/s" if s.median_fast_cps else ""
        heavy = s.fast_long_msgs >= p.paste_heavy_msgs
        add(
            "pasted_heavy" if heavy else "pasted",
            f"{s.fast_long_msgs} of {s.long_msgs} long messages arrived faster than typing allows "
            f"(over {p.max_typing_cps:g} chars/s since its previous message{speed})",
        )

    # A person with a catchphrase reposts one line; a script cycles through several. Only the latter counts.
    if s.repeated_texts >= p.script_min_texts and s.rotating_repeats >= p.script_min_rotations:
        if s.ordered_repeats >= p.script_min_ordered:
            add(
                "script_cycle",
                f"Cycles through a script: {s.repeated_texts} different messages reposted, and the same sequence "
                f"comes back ({s.ordered_repeats} steps repeat in order)",
            )
        else:
            add(
                "script_rotation",
                f"Rotates {s.repeated_texts} different canned messages, reposting each after the others "
                f"({s.rotating_repeats} reposts)",
            )

    # A viewer has a greeting or a pet phrase. An account working talking points brings several lines back, as is
    # or reworded, in stream after stream, and they make up much of what it says.
    talking_share = s.talking_msgs / s.msg_count if s.msg_count else 0.0
    if (
        s.talking_msgs >= p.talking_min_msgs
        and s.talking_streams >= p.talking_min_streams
        and s.talking_lines >= p.talking_min_lines
        and talking_share >= p.talking_min_share
    ):
        heavy = s.talking_streams >= p.talking_heavy_streams and s.talking_lines >= p.talking_heavy_lines
        add(
            "talking_points_heavy" if heavy else "talking_points",
            f"Works talking points: {s.talking_lines} lines come back, as is or reworded, across "
            f"{s.talking_streams} streams ({talking_share:.0%} of its messages)",
        )

    # Only telling for accounts that broadcast long messages: a chatty person often answers by name, not @handle.
    long_share = s.long_msgs / s.msg_count if s.msg_count else 0.0
    if s.replies_sent == 0 and s.msg_count >= p.min_msgs_for_iat and long_share >= p.ignored_min_long_share:
        heavy = s.replies_received >= p.ignored_heavy_replies and s.repliers >= p.ignored_heavy_repliers
        if heavy or (s.replies_received >= p.ignored_min_replies and s.repliers >= p.ignored_min_repliers):
            add(
                "ignores_replies",
                f"{s.replies_received} replies from {s.repliers} accounts, never @-replied to anyone",
                "ignores_replies_heavy" if heavy else None,
            )

    if s.long_msgs >= p.style_min_long_msgs and s.polished_msgs / s.long_msgs >= p.polished_share:
        add(
            "polished_prose",
            f"{s.polished_msgs} of {s.long_msgs} long messages are polished prose: capitalized, punctuated, "
            "no slang, emoji or casual spelling",
        )

    if s.em_dash_msgs >= p.em_dash_min_msgs:
        add("em_dashes", f"{s.em_dash_msgs} messages put em-dashes between words, common in AI-written text")

    if s.missing:
        add("missing_account", "Channel no longer returned by the API (terminated or hidden)")

    # How much an account posts, how new it is and what its name looks like say little on their own: plenty of
    # real viewers are prolific or new. These only add weight to an account that already shows a behavior signal.
    if behavior():
        if s.channels_seen >= p.min_channels_overlap:
            add("cross_channel", f"Seen in {s.channels_seen} different channels")
        if s.stream_chars >= 2 * p.volume_min_chars and s.stream_chars_ratio >= p.volume_heavy_ratio:
            add(
                "heavy_volume",
                f"Posted {s.stream_chars:,} characters in one stream, {s.stream_chars_ratio:.0f}x the median account",
            )
        elif s.stream_chars >= p.volume_min_chars and s.stream_chars_ratio >= p.volume_ratio:
            add(
                "high_volume",
                f"Posted {s.stream_chars:,} characters in one stream, {s.stream_chars_ratio:.0f}x the median account",
            )
        if not s.missing and s.account_age_days is not None:
            if s.account_age_days < 7:
                add("very_young_account", f"Account {s.account_age_days:.0f} days old when seen")
            elif s.account_age_days < p.young_account_days:
                add("young_account", f"Account {s.account_age_days:.0f} days old when seen")
        if s.alike_names and any(r.rule == "copy_ring" for r in reasons):
            add("look_alike_names", f"Handle resembles other ring members: {', '.join(s.alike_names[:3])}")

    # Copying long passages by hand from web pages leaves traces a prepared bot message doesn't have: the text is
    # cut at the 200-character limit mid-sentence and posted in parts, and lines and headings run together.
    copy_traces = s.continuations + s.glued_msgs
    if reasons and copy_traces >= p.manual_copy_min and copy_traces >= p.manual_copy_share * max(s.long_msgs, 1):
        add(
            "manual_copy",
            f"Copies text by hand: {s.continuations} passages split across messages, {s.glued_msgs} messages "
            "with line breaks lost in copying",
        )

    # Fixing one's own typo ("they*") is something a person does and a script has no reason to.
    if reasons and s.self_corrections >= p.self_correct_min:
        add("self_corrects", f'Fixes its own typos: {s.self_corrections} corrections like "word*" right after a message')

    # Holding conversations with several people is what real viewers do and scripts rarely manage.
    if reasons and s.reply_partners >= p.converse_min_partners:
        add("converses", f"Talks with others: replied to {s.reply_partners} different accounts")

    # Paying for super chats again and again costs real money; scripts and throwaway accounts seldom do.
    if reasons and s.superchats >= p.superchat_min:
        add("pays_superchats", f"Paid for {s.superchats} super chats")

    return ScoreResult(score=max(0.0, round(sum(r.weight for r in reasons), 2)), reasons=reasons)
