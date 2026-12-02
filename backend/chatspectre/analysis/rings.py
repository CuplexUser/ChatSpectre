"""Copy rings: groups of accounts that post several of the same distinct texts.

One shared text is common ("follow the money"). Two accounts that both post the same several unusual lines,
like the same few slogans and taunts, are almost always run by the same person or script.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class Ring:
    members: set[str]
    keys: set[str]  # shared texts that tie the members together
    partners: dict[str, set[str]] = field(default_factory=dict)  # member -> members it shares texts with
    shared: dict[str, set[str]] = field(default_factory=dict)  # member -> texts it shares with partners


def find_rings(key_authors: dict[str, set[str]], min_shared: int, max_authors: int) -> list[Ring]:
    """Connected groups of accounts where each link is a pair sharing at least `min_shared` distinct texts.

    Texts posted by more than `max_authors` accounts are crowd phrases ("first!") and are ignored.
    """
    pair_keys: dict[tuple[str, str], set[str]] = defaultdict(set)
    for key, authors in key_authors.items():
        if 2 <= len(authors) <= max_authors:
            for a, b in itertools.combinations(sorted(authors), 2):
                pair_keys[(a, b)].add(key)
    links = {pair: keys for pair, keys in pair_keys.items() if len(keys) >= min_shared}

    parent: dict[str, str] = {}

    def root(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        parent[root(a)] = root(b)
    rings: dict[str, Ring] = {}
    for (a, b), keys in links.items():
        ring = rings.setdefault(root(a), Ring(members=set(), keys=set()))
        ring.members |= {a, b}
        ring.keys |= keys
        ring.partners.setdefault(a, set()).add(b)
        ring.partners.setdefault(b, set()).add(a)
        ring.shared.setdefault(a, set()).update(keys)
        ring.shared.setdefault(b, set()).update(keys)
    return sorted(rings.values(), key=lambda r: (-len(r.members), -len(r.keys)))
