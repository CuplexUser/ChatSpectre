"""Per-account text features: how much an account writes, whether it types or pastes, whether it repeats itself,
and whether its prose reads like edited or generated text rather than chat.

Pure functions over plain Python values so they are easy to test.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

# Chat slang and casual spellings that polished or generated text almost never contains.
_CASUAL_WORDS = re.compile(
    r"\b(?:ya|yall|im|ive|dont|cant|wont|isnt|doesnt|didnt|wasnt|arent|thats|whats|lol|lmao|lmfao|rofl|omg|wtf|"
    r"smh|tbh|idk|imo|bro|bruh|gonna|wanna|gotta|kinda|sorta|cuz|coz|pls|plz|thx|nah|yea|yeah|ok|okay)\b",
    re.IGNORECASE,
)
_CASUAL_SHORT = re.compile(r"(?<![\w'.])(?:u|ur|i)(?![\w'.])")  # lowercase only: "u", "ur", "i"
_CASUAL_PUNCT = re.compile(r"[!?]{2,}|\.{3,}|…|\. \. ")
_STRETCHED = re.compile(r"([a-z])\1{2,}", re.IGNORECASE)  # "nooo", "youuuu"
_SHORTCODE = re.compile(r":[a-z0-9_+\-]+:", re.IGNORECASE)  # emoji as chat-downloader renders them
_OPENERS = "\"'“‘("
_CLOSERS = ".!?\"'”’)"
# An em-dash between two words ("charity—it's", "Europe — and"), not a dash used as a bullet.
_EM_DASH = re.compile(r"\w[  ]?—[  ]?\w")


def is_polished(text: str) -> bool:
    """Reads like edited prose: starts with a capital, ends with punctuation, no slang, emoji or casual spelling."""
    t = text.strip()
    if not t:
        return False
    first = t[0]
    if not (first.isupper() or first.isdigit() or first in _OPENERS):
        return False
    if t[-1] not in _CLOSERS:
        return False
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:  # shouting
        return False
    return not (
        _CASUAL_WORDS.search(t)
        or _CASUAL_SHORT.search(t)
        or _CASUAL_PUNCT.search(t)
        or _STRETCHED.search(t)
        or _SHORTCODE.search(t)
    )


def has_em_dash(text: str) -> bool:
    return bool(_EM_DASH.search(text))


@dataclass
class PasteStats:
    long_msgs: int
    fast_long_msgs: int  # long messages that arrived faster than anyone types
    median_fast_cps: float | None  # implied typing speed of those messages, characters per second


def paste_stats(
    messages_by_stream: Sequence[Sequence[tuple[float, int]]], long_chars: int, max_typing_cps: float
) -> PasteStats:
    """`messages_by_stream` holds (time in seconds, message length) per stream, in posting order.

    The time since the account's previous message is the most it can have spent typing the next one.
    A 180-character message nine seconds after the last one means 20 characters per second: pasted or generated.
    """
    long_msgs = 0
    fast_cps: list[float] = []
    for msgs in messages_by_stream:
        for i, (t, length) in enumerate(msgs):
            if length < long_chars:
                continue
            long_msgs += 1
            if i == 0:
                continue
            gap = t - msgs[i - 1][0]
            cps = length / gap if gap > 0 else float("inf")
            if cps > max_typing_cps:
                fast_cps.append(cps)
    finite = [c for c in fast_cps if np.isfinite(c)]
    return PasteStats(long_msgs, len(fast_cps), float(np.median(finite)) if finite else None)


def self_repeats(text_ids: Sequence[int], vectors: dict[int, np.ndarray], threshold: float) -> int:
    """Messages that repeat one of the account's own earlier messages, exactly or nearly (cosine >= threshold).

    `text_ids` are the account's eligible (long enough) texts in posting order; `vectors` maps text_id to a
    normalized embedding where one exists.
    """
    seen: list[int] = []
    seen_vecs: list[np.ndarray] = []
    repeats = 0
    for tid in text_ids:
        if tid in seen:
            repeats += 1
            continue
        vec = vectors.get(tid)
        if vec is not None and seen_vecs and float(np.max(np.stack(seen_vecs) @ vec)) >= threshold:
            repeats += 1
        seen.append(tid)
        if vec is not None:
            seen_vecs.append(vec)
    return repeats
