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


_MENTION = re.compile(r"@([\w.\-]+)")


_ELLIPSIS = re.compile(r"\.{2,}")


def mentioned_handles(text: str) -> set[str]:
    """Lowercased @handles mentioned in a message ("@viewer1234, really?" -> {"viewer1234"}).

    An ellipsis ends the handle: "@mike...gtsu" mentions "mike".
    """
    found = {_ELLIPSIS.split(m)[0].rstrip(".-").lower() for m in _MENTION.findall(text)}
    found.discard("")
    return found


class MentionResolver:
    """Works out which account an @mention means, one stream at a time.

    People seldom type a full handle in chat. They shorten it ("@mike..." for @Mike-nq7gb, "@toti" for @toti5300)
    or run the message straight into it ("@toti5300The nazis..."). Exact handles are looked up among every known
    account; a shortened or run-on handle only among accounts that already spoke in this stream, most recent first,
    since that is who a reply is addressed to.

    Feed messages in posting order: call `new_stream()` when the stream changes, `resolve()` for the mentions of a
    message, then `spoke()` for its author.
    """

    def __init__(self, handle_owner: dict[str, str], min_prefix: int = 3, min_run_on: int = 4) -> None:
        self.handle_owner = handle_owner  # lowercased handle without "@" -> author id
        self.min_prefix = min_prefix
        self.min_run_on = min_run_on
        self._speakers: dict[str, str] = {}  # handle -> author id; the last spoken is last

    def new_stream(self) -> None:
        self._speakers = {}

    def spoke(self, handle: str | None, author_id: str) -> None:
        if handle:
            self._speakers.pop(handle, None)
            self._speakers[handle] = author_id

    def resolve(self, token: str) -> str | None:
        if owner := self._speakers.get(token) or self.handle_owner.get(token):
            return owner
        for k in range(len(token) - 1, self.min_run_on - 1, -1):  # run on: "toti5300the"
            if owner := self._speakers.get(token[:k]):
                return owner
        if len(token) >= self.min_prefix:  # shortened: "mike" for "mike-nq7gb"
            for handle in reversed(self._speakers):
                if handle.startswith(token):
                    return self._speakers[handle]
        return None


@dataclass
class PasteStats:
    long_msgs: int
    fast_long_msgs: int  # long messages that arrived faster than anyone types
    median_fast_cps: float | None  # implied typing speed of those messages, characters per second


def paste_stats(
    messages_by_stream: Sequence[Sequence[tuple[float, int, bool]]], long_chars: int, max_typing_cps: float
) -> PasteStats:
    """`messages_by_stream` holds (time in seconds, message length, counted) per stream, in posting order.

    The time since the account's previous message is the most it can have spent typing the next one.
    A 180-character message nine seconds after the last one means 20 characters per second: pasted or generated.
    Messages with counted=False (reposts of the account's own earlier text) still mark the previous message
    but are not judged themselves: reposting a catchphrase is a different habit, scored separately.
    """
    long_msgs = 0
    fast_cps: list[float] = []
    for msgs in messages_by_stream:
        for i, (t, length, counted) in enumerate(msgs):
            if not counted or length < long_chars:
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


def label_repeats(text_ids: Sequence[int | None], vectors: dict[int, np.ndarray], threshold: float) -> list[int | None]:
    """Label one stream's messages so that a message and its later copies share a label.

    Copies are the same text, or nearly the same (embedding cosine >= threshold). `text_ids` holds None for
    messages too short to judge; they get None.
    """
    labels: list[int | None] = []
    label_of_text: dict[int, int] = {}
    label_vecs: list[np.ndarray] = []
    vec_labels: list[int] = []
    next_label = 0
    for tid in text_ids:
        if tid is None:
            labels.append(None)
            continue
        label = label_of_text.get(tid)
        vec = vectors.get(tid)
        if label is None and vec is not None and label_vecs:
            sims = np.stack(label_vecs) @ vec
            best = int(np.argmax(sims))
            if sims[best] >= threshold:
                label = vec_labels[best]
        if label is None:
            label, next_label = next_label, next_label + 1
        if tid not in label_of_text:
            label_of_text[tid] = label
            if vec is not None:
                label_vecs.append(vec)
                vec_labels.append(label)
        labels.append(label)
    return labels


@dataclass
class RepeatStats:
    repeats: int = 0  # messages that repeat one of the account's earlier messages in the same stream
    repeated_texts: int = 0  # distinct texts posted more than once
    max_repeats: int = 0  # most copies of a single text (a catchphrase shows up here)
    rotating_repeats: int = 0  # copies posted after a *different* repeated text came in between (A..B..A)
    ordered_repeats: int = 0  # steps from one repeated text to the next that already happened earlier (a script)


def repeat_stats(posts_by_stream: Sequence[Sequence[tuple[float, int | None]]], min_gap_s: float = 0) -> RepeatStats:
    """How an account repeats itself, from (time in seconds, repeat label) per message, per stream.

    A person with a catchphrase posts the same line again and again (A A . A . A). A script posts several
    canned messages in rotation (A . B C . A B C): every copy comes after other script lines, and the steps
    from one line to the next (A->B, B->C) recur. Only copies posted at least `min_gap_s` after the previous
    copy count as rotation or order: someone re-pasting a block three times in two minutes is insisting,
    while a script brings its lines back over the course of the stream.
    """
    st = RepeatStats()
    for posts in posts_by_stream:
        counts: dict[int, int] = {}
        for _, label in posts:
            if label is not None:
                counts[label] = counts.get(label, 0) + 1
        repeated = {label for label, n in counts.items() if n > 1}
        if not repeated:
            continue
        st.repeated_texts += len(repeated)
        st.max_repeats = max(st.max_repeats, max(counts[label] for label in repeated))
        script = [(t, label) for t, label in posts if label in repeated]
        spaced = [False] * len(script)  # a copy that came back after a real pause
        last_seen: dict[int, int] = {}
        for i, (t, label) in enumerate(script):
            if label in last_seen:
                st.repeats += 1
                prev = last_seen[label]
                spaced[i] = t - script[prev][0] >= min_gap_s
                if spaced[i] and any(other != label for _, other in script[prev + 1 : i]):
                    st.rotating_repeats += 1
            last_seen[label] = i
        steps: set[tuple[int, int]] = set()
        for i in range(1, len(script)):
            a, b = script[i - 1][1], script[i][1]
            if a == b:
                continue
            if (a, b) in steps and spaced[i - 1] and spaced[i]:
                st.ordered_repeats += 1
            steps.add((a, b))
    return st


# Signs that text was copied by hand from a web page: line breaks dropped, so lines and headings run together
# ("togetherPushing", "sake.They", "CIRCUMCISIONWhen"). Name-style capitals (YouTube, DeSantis) don't match.
_GLUED = re.compile(r"[a-z]{3}[A-Z][a-z]{2}|[a-z]{2}[.!?][A-Z][a-z]|[A-Z]{4}[a-z]{3}|[A-Z]{4}[A-Z][a-z]{2}")
_SENTENCE_END = ".!?\"'”’)"


@dataclass
class TalkingPoints:
    msgs: int = 0  # messages whose line, exact or reworded, also turns up in another stream
    streams: int = 0  # streams with at least one such message
    lines: int = 0  # distinct lines (with their rewordings) that come back in `min_line_streams` or more streams


def talking_points(
    posts: Sequence[tuple[str, int | None]],
    vectors: dict[int, np.ndarray],
    threshold: float,
    min_line_streams: int = 3,
) -> TalkingPoints:
    """Lines an account carries from stream to stream, from (stream, text id) per message.

    Messages whose texts are the same or alike (embedding cosine >= threshold, directly or through a chain of
    rewordings) form one line. "Our Peace President will lead us…Bibi will lead him" and "Our Peace President will
    decide for us…Bibi will decide for him" are one line. Texts without a vector (too short) are left out.
    """
    tids = sorted({tid for _, tid in posts if tid is not None and tid in vectors})
    if not tids:
        return TalkingPoints()
    index = {tid: i for i, tid in enumerate(tids)}
    mat = np.stack([vectors[t] for t in tids])
    parent = list(range(len(tids)))

    def root(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in zip(*np.nonzero(np.triu(mat @ mat.T >= threshold, 1)), strict=True):
        parent[root(int(i))] = root(int(j))
    line_streams: dict[int, set[str]] = {}
    line_msgs: dict[int, int] = {}
    for video, tid in posts:
        if tid is None or tid not in index:
            continue
        line = root(index[tid])
        line_streams.setdefault(line, set()).add(video)
        line_msgs[line] = line_msgs.get(line, 0) + 1
    recurring = [line for line, streams in line_streams.items() if len(streams) >= 2]
    return TalkingPoints(
        msgs=sum(line_msgs[line] for line in recurring),
        streams=len(set().union(*(line_streams[line] for line in recurring))) if recurring else 0,
        lines=sum(1 for line in recurring if len(line_streams[line]) >= min_line_streams),
    )


def has_glued_lines(text: str) -> bool:
    return bool(_GLUED.search(text))


def is_continuation(
    prev_text: str, prev_t: float, text: str, t: float, max_gap_s: float, min_part_chars: int = 100
) -> bool:
    """`text` carries on `prev_text`: one long passage split over chat messages (200 characters each at most).

    It follows within seconds, the previous part is long (a passage cut at the limit, not a quick "lol"),
    and either the previous part stops mid-sentence or this part starts mid-sentence.
    """
    if not prev_text or not text or t - prev_t > max_gap_s or len(prev_text.strip()) < min_part_chars:
        return False
    first = text.lstrip()[:1]
    starts_mid = bool(first) and (first.islower() or first in "•-–—,;")
    return starts_mid or prev_text.rstrip()[-1:] not in _SENTENCE_END


def max_chars_in_window(msgs: Sequence[tuple[float, int]], window_s: float, min_msgs: int = 1) -> int:
    """Most characters posted within `window_s` seconds by at least `min_msgs` messages (a burst).

    `msgs` are (time s, length) pairs in time order.
    """
    best = total = start = 0
    for end, (t, length) in enumerate(msgs):
        total += length
        while t - msgs[start][0] > window_s:
            total -= msgs[start][1]
            start += 1
        if end - start + 1 >= min_msgs:
            best = max(best, total)
    return best


# "they*", "*their", "and*": a lone word fixing a typo in the message just sent.
_CORRECTION = re.compile(r"^\s*(?:\*[\w'’\-]{1,24}|[\w'’\-]{1,24}\*)\s*$")


def is_self_correction(text: str, prev_t: float | None, t: float, max_gap_s: float = 60) -> bool:
    """A typo correction posted right after the account's own previous message: something a person does."""
    return prev_t is not None and t - prev_t <= max_gap_s and bool(_CORRECTION.match(text))


_KEY_SQUEEZE = re.compile(r"(.)\1+")
_WORD = re.compile(r"[a-z0-9']+")


def ring_key(norm_text: str, min_words: int) -> str | None:
    """Key for spotting the same text posted by different accounts, or None when the text is too generic.

    The key is the words alone, with letter stretching squeezed, so "kiev in threeee days" with two laughing emoji
    and "kiev in threee days" with one match. Emoji don't count as words, so emoji-only spam and two-word reactions
    never tie accounts together.
    """
    words = _WORD.findall(_SHORTCODE.sub(" ", norm_text))
    if len(words) < min_words:
        return None
    return _KEY_SQUEEZE.sub(r"\1", " ".join(words))


_AUTO_SUFFIX = re.compile(r"-[a-z0-9]{3,5}$")  # YouTube adds "-f6z1o" when a chosen handle is taken


def name_stem(display_name: str) -> str:
    """"@Sam-a1b2c" -> "sam", "@RedEagleNews-y8z" -> "redeaglenews", "@sunnyday1355" -> "sunnyday"."""
    name = display_name.lstrip("@").lower()
    name = _AUTO_SUFFIX.sub("", name)
    return re.sub(r"[\d_.\-]+", "", name) or name


def names_alike(a: str, b: str, threshold: float) -> bool:
    from difflib import SequenceMatcher

    sa, sb = name_stem(a), name_stem(b)
    if len(sa) < 3 or len(sb) < 3:
        return False
    return sa == sb or SequenceMatcher(None, sa, sb).ratio() >= threshold
