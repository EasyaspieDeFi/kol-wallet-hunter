"""Exit-side accounting for the shortlist.

`capture_ratio = realized_roi / peak_roi` is the column that matters most here.
Being early is common; converting early into realised PnL is not. A wallet with a
40x peak and a 0.02 capture ratio was a bagholder, not an operator, and the
ranking must be able to tell the difference.
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from ..config import Settings
from ..lib.stats import safe_div
from ..lib.timeutil import to_utc
from ..models import EventRecord, PairInfo, Side, Swap, WalletEvent
from ..providers.base import TradeSource
from ..providers.registry import Registry
from .candles import peak_price_between


def fetch_sell_swaps(
    registry: Registry,
    event: EventRecord,
    pairs: list[PairInfo],
    settings: Settings,
    wallets: set[str],
) -> list[Swap]:
    """Sells in [anchor, anchor + forward_hours], filtered to the shortlist."""
    anchor = to_utc(event.anchor_ts) if event.anchor_ts else None
    if anchor is None or not event.mint or not wallets:
        return []

    forward = timedelta(hours=float(settings.buyers.get("forward_hours", 168)))
    source = registry.typed("trade_source", TradeSource, required=False)
    if source is None:
        return []

    collected: dict[tuple[str, int], Swap] = {}
    for pair in list(pairs) or [None]:
        for swap in source.trades(event.mint, anchor, anchor + forward, side=Side.SELL, pair=pair):
            if swap.wallet in wallets:
                collected[(swap.sig, swap.ix_index)] = swap
    return sorted(collected.values(), key=lambda s: (s.ts, s.slot or 0, s.ix_index))


def apply_exits(
    wallet_events: list[WalletEvent],
    sells: list[Swap],
    event: EventRecord,
    df: pd.DataFrame,
) -> list[WalletEvent]:
    """Attach realised ROI, peak ROI and capture ratio to each WalletEvent."""
    by_wallet: dict[str, list[Swap]] = {}
    for swap in sells:
        by_wallet.setdefault(swap.wallet, []).append(swap)

    for we in wallet_events:
        entry = we.entry_vwap
        wallet_sells = sorted(by_wallet.get(we.wallet, []), key=lambda s: (s.ts, s.ix_index))

        sold_usd = sum(s.usd for s in wallet_sells)
        sold_units = sum(abs(s.base_amt) for s in wallet_sells)
        bought_units = we.remaining_units or safe_div(we.buy_usd, entry)

        we.sold_usd = sold_usd
        we.exit_ts = wallet_sells[-1].ts if wallet_sells else None
        we.remaining_units = max(0.0, (bought_units or 0.0) - sold_units)

        # Peak ROI is measured from entry to the event peak — the best the
        # position was ever worth, whether or not they took it.
        if event.pump_peak_ts and entry > 0:
            peak_price = peak_price_between(df, we.first_buy_ts, to_utc(event.pump_peak_ts))
            we.peak_roi = (peak_price / entry - 1.0) if peak_price else None

        if entry > 0 and bought_units > 0:
            exit_vwap = safe_div(sold_usd, sold_units) if sold_units > 0 else 0.0
            if sold_units > 0:
                realized = (exit_vwap / entry) - 1.0
            else:
                # Never sold inside the forward window: mark to the last close.
                last_price = float(df["c"].iloc[-1]) if not df.empty else 0.0
                realized = (last_price / entry - 1.0) if last_price > 0 else 0.0
                we.flags = sorted({*we.flags, "unrealized_marked_to_market"})
            we.realized_roi = realized

        if we.realized_roi is not None and we.peak_roi:
            we.capture_ratio = max(0.0, min(1.5, safe_div(we.realized_roi, we.peak_roi)))

    return wallet_events
