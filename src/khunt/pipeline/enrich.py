"""Wallet enrichment: base rates, funding graph, clustering.

The base-rate denominator is the whole ballgame. A wallet that buys every new
token on Solana appears "early" on every pump by construction and will dominate a
naive ranking. `distinct_tokens_bought` is what turns "was early 3 times" into
"was early 3 times out of 4 attempts" versus "out of 900".

A wallet whose denominator is unknown is left as None and **excluded from
ranking** by score.py — never scored optimistically.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..config import Settings
from ..lib.graph import cluster_wallets
from ..lib.timeutil import to_utc
from ..models import WalletContext, WalletEvent
from ..providers.base import FundingSource, WalletHistorySource
from ..providers.registry import Registry


def enrich_wallets(
    registry: Registry,
    settings: Settings,
    addresses: list[str],
    *,
    t_from: datetime,
    t_to: datetime,
    existing: dict[str, WalletContext] | None = None,
) -> dict[str, WalletContext]:
    """Populate base rates and funding info. Degrades loudly, not silently."""
    contexts: dict[str, WalletContext] = dict(existing or {})
    history = registry.typed("wallet_history", WalletHistorySource, required=False)
    funding = registry.typed("funding_source", FundingSource, required=False)

    if history is None:
        registry.warnings.append(
            "wallet_history unavailable: base rates cannot be computed, so no wallet "
            "can be ranked. This is a hard degradation, not a cosmetic one."
        )
    if funding is None:
        registry.warnings.append("funding_source unavailable: funding-graph clustering is disabled")

    for address in sorted(set(addresses)):
        ctx = contexts.get(address) or WalletContext(address=address)
        ctx.is_infrastructure = ctx.is_infrastructure or settings.is_infrastructure(address)
        if ctx.is_infrastructure:
            ctx.label = ctx.label or settings.label_for(address)
            ctx.label_source = ctx.label_source or "known_addresses.yaml"

        if history is not None and ctx.distinct_tokens_bought is None:
            stats = history.wallet_stats(address, to_utc(t_from), to_utc(t_to))
            if stats is not None:
                ctx.distinct_tokens_bought = stats.distinct_tokens_bought
                ctx.total_buys = stats.total_buys
                ctx.window_days = stats.window_days
                ctx.first_seen_ts = ctx.first_seen_ts or stats.first_seen_ts

        if funding is not None and ctx.first_funder is None:
            info = funding.first_funder(address)
            if info is not None:
                ctx.first_funder = info.first_funder
                ctx.first_funded_ts = info.first_funded_ts

        contexts[address] = ctx

    return contexts


def build_clusters(
    contexts: dict[str, WalletContext],
    wallet_events: list[WalletEvent],
    settings: Settings,
) -> dict[str, WalletContext]:
    """Assign cluster ids so one operator's 50 wallets collapse to one entry."""
    cfg = settings.cluster
    addresses = sorted(contexts)

    funder_of = {a: contexts[a].first_funder for a in addresses}
    funded_at = {
        a: (to_utc(contexts[a].first_funded_ts).timestamp() if contexts[a].first_funded_ts else None)
        for a in addresses
    }

    # Per-event entry times, used to measure how tightly two wallets move together.
    by_event: dict[str, dict[str, float]] = {}
    for we in wallet_events:
        by_event.setdefault(we.event_id, {})[we.wallet] = to_utc(we.first_buy_ts).timestamp()

    shared: dict[tuple[str, str], list[float]] = {}
    for entries in by_event.values():
        members = sorted(entries)
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                shared.setdefault((a, b), []).append(entries[a] - entries[b])

    assignment = cluster_wallets(
        addresses,
        funder_of=funder_of,
        funded_at=funded_at,
        shared_events=shared,
        same_funder_window_s=float(cfg.get("same_funder_window_h", 6)) * 3600.0,
        cooccur_min_events=int(cfg.get("cooccur_min_events", 3)),
        cooccur_median_dt_s=float(cfg.get("cooccur_median_dt_s", 30)),
    )

    sizes: dict[str, int] = {}
    for cluster_id in assignment.values():
        sizes[cluster_id] = sizes.get(cluster_id, 0) + 1
    for address, cluster_id in assignment.items():
        contexts[address].cluster_id = cluster_id
        contexts[address].cluster_size = sizes[cluster_id]
    return contexts


def study_window(wallet_events: list[WalletEvent], settings: Settings) -> tuple[datetime, datetime]:
    """The span base rates are measured over: first buy to last buy, padded."""
    stamps = [to_utc(we.first_buy_ts) for we in wallet_events]
    if not stamps:
        now = datetime.now(tz=to_utc(datetime.now().astimezone()).tzinfo)
        return now - timedelta(days=90), now
    pad = timedelta(hours=float(settings.buyers.get("forward_hours", 168)))
    return min(stamps) - timedelta(days=1), max(stamps) + pad
