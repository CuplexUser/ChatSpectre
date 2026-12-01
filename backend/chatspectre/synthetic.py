"""Synthetic chat data with planted bots, for tests and for trying the dashboard without YouTube.

Planted bots post at near-constant intervals, use reworded copies of a campaign message, have young
accounts, join right after a marked chapter and show up on several channels. Human accounts post at
random (Poisson) times with unrelated text.
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .collect.ingest import ChatMessage, store_batch
from .db import transaction

CAMPAIGNS = [
    [
        "this stream is full of lies, everyone unsubscribe now",
        "everyone unsubscribe now, this stream is full of lies",
        "this whole stream is full of lies, unsubscribe now",
        "honestly this stream is full of lies, everyone should unsubscribe",
        "unsubscribe now everyone, this stream is just full of lies",
        "this stream is nothing but lies, everyone unsubscribe now",
    ],
    [
        "the real truth is in the link in my channel description",
        "check the link in my channel description for the real truth",
        "the real truth is in my channel description link",
        "go to the link in my channel description to learn the real truth",
        "find the real truth at the link in my channel description",
    ],
]

VOCAB = (
    "apple river window guitar coffee mountain pencil rocket garden yellow thunder blanket camera dragon "
    "forest hammer island jacket kitten ladder magnet needle orange planet quilt rabbit saddle tomato umbrella "
    "violin wagon xylophone yogurt zebra anchor bakery candle desert engine falcon glacier harbor igloo jungle "
    "kettle lantern meadow nectar oyster parrot quartz robin sunset tunnel unicorn valley walnut cactus breeze "
    "copper dolphin ember fossil goblin hazel ivory jasmine koala lemon marble nickel olive pepper quiver radar "
    "silver tulip urchin velvet willow yarn zinnia acorn beacon cobalt drizzle eclipse fiddle gravel horizon "
    "inkwell jigsaw kayak lagoon mosaic nutmeg orbit pebble quarry ripple spruce tundra uplink vortex wombat "
    "basil cedar dune ferret granite heron iris juniper kelp lilac maple nimbus otter plume quokka raven sable "
    "thistle umber vapor wren yonder zephyr amber bison clover dahlia egret flint ginger hollow indigo jade"
).split()

FILLER = "the a is was and so but really kinda maybe just very".split()


@dataclass
class SyntheticResult:
    channels: list[str]
    streams: list[str]
    bots: list[str]
    humans: list[str]


def _human_text(rng: random.Random) -> str:
    words = rng.sample(VOCAB, rng.randint(3, 7)) + rng.sample(FILLER, rng.randint(0, 3))
    rng.shuffle(words)
    return " ".join(words)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def generate(
    conn: sqlite3.Connection,
    seed: int = 7,
    n_channels: int = 3,
    n_humans: int = 120,
    n_bots: int = 6,
    stream_minutes: int = 90,
) -> SyntheticResult:
    rng = random.Random(seed)
    now = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)
    channels = [f"UCsynthchannel{i:010d}xx" for i in range(n_channels)]
    bots = [f"UCsynthbot{i:014d}xx" for i in range(n_bots)]
    humans = [f"UCsynthhuman{i:012d}xx" for i in range(n_humans)]

    with transaction(conn):
        for i, ch in enumerate(channels):
            conn.execute(
                "INSERT OR REPLACE INTO channels(channel_id, handle, title, tracked, added_at) VALUES(?, ?, ?, 1, ?)",
                (ch, f"@synthetic{i}", f"Synthetic Channel {chr(65 + i)}", _iso(now)),
            )

    streams: list[str] = []
    messages: list[ChatMessage] = []
    duration_s = stream_minutes * 60
    chapter_offsets_s = [0, 20 * 60, 50 * 60]
    msg_seq = 0

    for ci, ch in enumerate(channels):
        start = now - timedelta(days=3 * (n_channels - ci))
        video_id = f"synth{ci:06d}"
        streams.append(video_id)
        description = "Show notes\n" + "\n".join(
            f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d} Topic {k + 1}" for k, s in enumerate(chapter_offsets_s)
        )
        with transaction(conn):
            conn.execute(
                """INSERT OR REPLACE INTO streams(video_id, channel_id, title, description, live_status,
                       actual_start, actual_end, record_state, record_mode)
                   VALUES(?, ?, ?, ?, 'completed', ?, ?, 'done', 'replay')""",
                (
                    video_id,
                    ch,
                    f"Synthetic broadcast {ci + 1}",
                    description,
                    _iso(start),
                    _iso(start + timedelta(seconds=duration_s)),
                ),
            )
            conn.execute("DELETE FROM chapters WHERE video_id = ?", (video_id,))
            conn.executemany(
                "INSERT INTO chapters(video_id, start_ms, label, source) VALUES(?, ?, ?, 'description')",
                [(video_id, s * 1000, f"Topic {k + 1}") for k, s in enumerate(chapter_offsets_s)],
            )

        def add(author: str, t_s: float, text: str) -> None:
            nonlocal msg_seq
            msg_seq += 1
            messages.append(
                ChatMessage(
                    message_id=f"synthmsg{msg_seq:09d}",
                    video_id=video_id,
                    author_id=author,
                    author_name=author.replace("UCsynth", "").rstrip("x"),
                    text=text,
                    ts_us=int((start.timestamp() + t_s) * 1_000_000),
                    offset_ms=int(t_s * 1000),
                )
            )

        # Humans: a random subset per stream, Poisson posting between random join and leave times.
        for human in rng.sample(humans, k=int(n_humans * 0.6)):
            t = rng.uniform(0, duration_s * 0.8)
            leave = rng.uniform(t, duration_s)
            mean_gap = rng.uniform(60, 400)
            while t < leave:
                add(human, t, _human_text(rng))
                t += rng.expovariate(1 / mean_gap)

        # Bots: join right after the chapter at 20:00 and post on a fixed cadence until near the end.
        for bi, bot in enumerate(bots):
            campaign = CAMPAIGNS[bi % len(CAMPAIGNS)]
            interval = 40 + 5 * (bi % 3)
            t = chapter_offsets_s[1] + rng.uniform(5, 60)
            stop = rng.uniform(duration_s * 0.75, duration_s)
            while t < stop:
                add(bot, t, rng.choice(campaign))
                t += interval + rng.uniform(-1.5, 1.5)

    for i in range(0, len(messages), 500):
        store_batch(conn, messages[i : i + 500], [])

    with transaction(conn):
        for bot in bots:
            conn.execute(
                "UPDATE authors SET created_at = ?, subscriber_count = 0, subs_hidden = 0, video_count = 0, "
                "enriched_at = ? WHERE author_id = ?",
                (_iso(now - timedelta(days=rng.randint(10, 30))), _iso(now), bot),
            )
        for human in humans:
            conn.execute(
                "UPDATE authors SET created_at = ?, subscriber_count = ?, subs_hidden = 0, video_count = ?, "
                "enriched_at = ? WHERE author_id = ?",
                (
                    _iso(now - timedelta(days=rng.randint(200, 4000))),
                    rng.randint(0, 500),
                    rng.randint(0, 40),
                    _iso(now),
                    human,
                ),
            )

    return SyntheticResult(channels=channels, streams=streams, bots=bots, humans=humans)
