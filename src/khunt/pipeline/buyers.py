"""Early-buyer extraction.

Three things here are load-bearing:

  1. **Owner, never token account.** Keying a wallet on its ATA splits one trader
     into many and destroys every per-wallet statistic downstream.
  2. **All pairs, including the bonding curve.** The earliest cohort trades on
     the curve; querying only the AMM makes them invisible.
  3. **Infrastructure removal is two-layer** — a curated denylist plus a
     share-of-flow heuristic, because the addresses nobody has labelled yet are
     exactly the ones that would otherwise top the ranking.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from ..config import Settings
from ..lib.stats import safe_div
from ..lib.timeutil import to_utc
from ..models import EventRecord, PairInfo, Side, Swap, WalletEvent
from ..providers.base import TradeSource
from ..providers.registry import Registry


def infrastructure_addresses(swaps: list[Swap], settings: Settings, threshold: float) -> dict[str, str]:
    """address -> reason, for everything that must never be scored as alpha.

    The heuristic layer catches unlabelled routers and market makers: an address
    on one side of more than `threshold` of a token's flow is plumbing, not a
    trader with a view.
    """
    flagged: dict[str, str] = {}
    counts: dict[str, int] = defaultdict(int)
    for swap in swaps:
        counts[swap.wallet] += 1
        if settings.is_infrastructure(swap.wallet):
            flagged[swap.wallet] = f"known:{settings.label_for(swap.wallet)}"

    total = len(swaps)
    if total >= 20:  # share-of-flow is meaningless on a handful of trades
        for address, count in counts.items():
            share = safe_div(count, total)
            if share > threshold and address not in flagged:
                flagged[address] = f"heuristic:share={share:.2f}"
    return flagged


def fetch_buy_swaps(
    registry: Registry,
    event: EventRecord,
    pairs: list[PairInfo],
    settings: Settings,
    *,
    lookback: timedelta | None = None,
) -> list[Swap]:
    """All buys for the mint in [anchor - lookback, anchor], across every pair."""
    cfg = settings.buyers
    anchor = to_utc(event.anchor_ts) if event.anchor_ts else None
    if anchor is None or not event.mint:
        return []

    span = lookback or timedelta(hours=float(cfg.get("lookback_hours", 24)))
    t_from = anchor - span
    # A trade cannot precede the pool it happened in.
    pair_births = [to_utc(p.created_at) for p in pairs if p.created_at]
    if pair_births:
        t_from = max(t_from, min(pair_births))

    source = registry.typed("trade_source", TradeSource, required=False)
    if source is None:
        return []

    collected: dict[tuple[str, int], Swap] = {}
    targets: list[PairInfo | None] = list(pairs) or [None]
    for pair in targets:
        for swap in source.trades(event.mint, t_from, anchor, side=Side.BUY, pair=pair):
            collected[(swap.sig, swap.ix_index)] = swap  # dedupe across pairs

    return sorted(collected.values(), key=lambda s: (s.ts, s.slot or 0, s.ix_index))


def extract_early_buyers(
    swaps: list[Swap],
    event: EventRecord,
    settings: Settings,
    *,
    infra: dict[str, str] | None = None,
) -> list[WalletEvent]:
    """Group buys into one WalletEvent per wallet. Pure — no I/O, easy to test."""
    cfg = settings.buyers
    min_buy_usd = float(cfg.get("min_buy_usd", 50.0))
    threshold = float(cfg.get("infra_share_threshold", 0.20))
    flagged = infra if infra is not None else infrastructure_addresses(swaps, settings, threshold)

    by_wallet: dict[str, list[Swap]] = defaultdict(list)
    for swap in swaps:
        if swap.side is not Side.BUY or swap.wallet in flagged:
            continue
        by_wallet[swap.wallet].append(swap)

    pump_ts = to_utc(event.pump_start_ts) if event.pump_start_ts else None
    mention_ts = to_utc(event.mention_ts) if event.mention_ts else None

    out: list[WalletEvent] = []
    for wallet, wallet_swaps in by_wallet.items():
        # Slot ordering, not wall clock: provider clocks disagree sub-minute and
        # sub-minute is exactly the resolution that matters here.
        wallet_swaps.sort(key=lambda s: (s.slot if s.slot is not None else 0, s.ts, s.ix_index))
        buy_usd = sum(s.usd for s in wallet_swaps)
        if buy_usd < min_buy_usd:
            continue

        first = wallet_swaps[0]
        units = sum(abs(s.base_amt) for s in wallet_swaps)
        flags = sorted({f for s in wallet_swaps for f in s.flags})

        out.append(
            WalletEvent(
                wallet=wallet,
                event_id=event.id,
                first_buy_ts=first.ts,
                first_buy_sig=first.sig,
                first_buy_slot=first.slot,
                n_buys=len(wallet_swaps),
                buy_usd=buy_usd,
                entry_vwap=safe_div(buy_usd, units) if units else first.price_usd,
                lead_vs_pump_s=int((pump_ts - to_utc(first.ts)).total_seconds()) if pump_ts else None,
                lead_vs_mention_s=int((mention_ts - to_utc(first.ts)).total_seconds()) if mention_ts else None,
                remaining_units=units,
                flags=flags,
            )
        )

    # Earliest first, then size; wallet address breaks ties so runs are stable.
    return sorted(out, key=lambda w: (w.first_buy_ts, -w.buy_usd, w.wallet))


def shortlist(wallet_events: list[WalletEvent], limit: int) -> list[WalletEvent]:
    """Top-N by USD bought. Exits and enrichment are far too costly for the tail."""
    ordered = sorted(wallet_events, key=lambda w: (-w.buy_usd, w.wallet))
    return ordered[: max(0, int(limit))]


def anchor_for(event: EventRecord) -> datetime | None:
    """anchor = min(mention_ts, pump_start_ts). Both are meaningful; the earlier
    one bounds the buyer scan."""
    candidates = [to_utc(t) for t in (event.mention_ts, event.pump_start_ts) if t is not None]
    return min(candidates) if candidates else None
