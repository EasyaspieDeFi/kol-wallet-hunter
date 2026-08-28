"""Funding-graph clustering via union-find.

Mandatory, not a refinement: one operator running 50 wallets will otherwise fill
the entire top-50 report with a single entity and make the corpus look far deeper
than it is.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations


class UnionFind:
    """Union-find with path compression and union-by-size.

    Deterministic: the representative of a set is always the lexicographically
    smallest member, so cluster ids are stable across runs regardless of insert
    order. Report determinism depends on this.
    """

    def __init__(self, items: Iterable[str] = ()) -> None:
        self._parent: dict[str, str] = {}
        self._size: dict[str, int] = {}
        for item in items:
            self.add(item)

    def add(self, item: str) -> None:
        if item not in self._parent:
            self._parent[item] = item
            self._size[item] = 1

    def find(self, item: str) -> str:
        self.add(item)
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:  # path compression
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self._size[ra] < self._size[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        self._size[ra] += self._size[rb]

    def groups(self) -> dict[str, list[str]]:
        """root -> sorted members, where root is the smallest member (stable)."""
        buckets: dict[str, list[str]] = {}
        for item in self._parent:
            buckets.setdefault(self.find(item), []).append(item)
        return {min(members): sorted(members) for members in buckets.values()}


def cluster_wallets(
    wallets: Iterable[str],
    *,
    funder_of: dict[str, str | None],
    funded_at: dict[str, float | None],
    shared_events: dict[tuple[str, str], list[float]],
    same_funder_window_s: float,
    cooccur_min_events: int,
    cooccur_median_dt_s: float,
) -> dict[str, str]:
    """Return wallet -> cluster_id.

    Two edge types, both required:
      1. shared first-funder, funded within `same_funder_window_s` of each other
      2. co-occurrence on >= N events with near-identical entry timing

    Edge 2 alone would merge everyone who bought the same three pumps; edge 1
    alone misses operators who fund from rotating sources. Requiring the timing
    to be tight on edge 2 is what keeps it from over-merging.
    """
    addresses = sorted(set(wallets))
    uf = UnionFind(addresses)

    by_funder: dict[str, list[str]] = {}
    for wallet in addresses:
        funder = funder_of.get(wallet)
        if funder:
            by_funder.setdefault(funder, []).append(wallet)

    for siblings in by_funder.values():
        for a, b in combinations(sorted(siblings), 2):
            ta, tb = funded_at.get(a), funded_at.get(b)
            if ta is None or tb is None or abs(ta - tb) <= same_funder_window_s:
                uf.union(a, b)

    for a, b in combinations(addresses, 2):
        deltas = shared_events.get((a, b)) or shared_events.get((b, a)) or []
        if len(deltas) < cooccur_min_events:
            continue
        ordered = sorted(abs(d) for d in deltas)
        mid = len(ordered) // 2
        med = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0
        if med < cooccur_median_dt_s:
            uf.union(a, b)

    return {wallet: uf.find(wallet) for wallet in addresses}
