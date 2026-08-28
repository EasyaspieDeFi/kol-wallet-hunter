"""Copyability simulation.

The score says "they were right." This says "could *you* have made money?" Those
diverge constantly, and the gap is the entire point of the exercise.

`lag_survival` is the gate: the fraction of a wallet's edge that survives the
latency you actually have. A wallet whose edge evaporates in the 45 seconds it
takes to see and mirror a trade is not a copy target no matter how high it scores.
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from ..config import Settings
from ..lib.stats import cumsum, max_drawdown, mean, safe_div
from ..lib.timeutil import to_utc
from ..models import CopyResult, CopyTrade, EventRecord, WalletEvent
from .candles import price_at

__all__ = ["simulate_copy", "sweep_lag"]


def _exit_price(
    df: pd.DataFrame,
    entry_ts,
    px_in: float,
    event: EventRecord,
    cfg: dict,
) -> tuple[float, str]:
    """First of take-profit / stop-loss / time-stop, evaluated minute by minute.

    Evaluated in that order within a minute: if a candle's range spans both the
    TP and the SL we assume the stop. Assuming the better fill is how backtests
    lie to you.
    """
    take_profit = px_in * (1.0 + float(cfg.get("take_profit", 1.0)))
    stop_loss = px_in * (1.0 + float(cfg.get("stop_loss", -0.5)))
    horizon = to_utc(entry_ts) + timedelta(hours=float(cfg.get("time_stop_h", 24)))

    window = df.loc[(df.index >= entry_ts) & (df.index <= horizon)]
    if window.empty:
        return px_in, "no_data"

    for _, row in window.iterrows():
        low, high = float(row["l"] or row["c"]), float(row["h"] or row["c"])
        if low <= stop_loss:
            return stop_loss, "stop_loss"
        if high >= take_profit:
            return take_profit, "take_profit"
    return float(window["c"].iloc[-1]), "time_stop"


def simulate_copy(
    wallet: str,
    wallet_events: list[WalletEvent],
    events: dict[str, EventRecord],
    frames: dict[str, pd.DataFrame],
    settings: Settings,
    *,
    lag_s: float | None = None,
    size_usd: float | None = None,
) -> CopyResult:
    cfg = settings.simulate
    detect_lag = float(cfg.get("detect_lag_s", 30))
    exec_lag = float(cfg.get("exec_lag_s", 15))
    total_lag = float(lag_s) if lag_s is not None else detect_lag + exec_lag
    size = float(size_usd) if size_usd is not None else float(cfg.get("size_usd", 500.0))
    slippage_bps = float(cfg.get("slippage_bps", 100.0))
    impact_k = float(cfg.get("impact_k", 0.5))
    dex_fee = float(cfg.get("dex_fee", 0.0025))
    fixed_cost = float(cfg.get("tx_fee_usd", 0.02)) + float(cfg.get("priority_fee_usd", 0.5))

    trades: list[CopyTrade] = []
    for we in sorted(wallet_events, key=lambda w: to_utc(w.first_buy_ts)):
        event = events.get(we.event_id)
        df = frames.get(we.event_id)
        if event is None or df is None or df.empty:
            trades.append(CopyTrade(event_id=we.event_id, skipped="no_candles"))
            continue

        # You cannot act at their timestamp. You act after detection + execution.
        entry_ts = to_utc(we.first_buy_ts) + timedelta(seconds=total_lag)
        px_mark = price_at(df, entry_ts)
        if px_mark is None:
            trades.append(CopyTrade(event_id=we.event_id, skipped="no_price"))
            continue

        liquidity = float((event.detect_meta or {}).get("liquidity_usd") or 0.0)
        impact_bps = impact_k * safe_div(size, max(liquidity, 1.0)) * 10_000.0
        px_in = px_mark * (1.0 + (slippage_bps + impact_bps) / 10_000.0)
        px_out, why = _exit_price(df, entry_ts, px_in, event, cfg)

        costs = fixed_cost + size * dex_fee * 2.0  # entry and exit
        pnl = size * (safe_div(px_out, px_in, 1.0) - 1.0) - costs

        # Zero-lag counterfactual: their fill, same costs. The denominator of
        # lag_survival, and the only honest way to price your own latency.
        px_zero_mark = price_at(df, to_utc(we.first_buy_ts)) or px_mark
        px_zero = px_zero_mark * (1.0 + (slippage_bps + impact_bps) / 10_000.0)
        px_out_zero, _ = _exit_price(df, to_utc(we.first_buy_ts), px_zero, event, cfg)
        pnl_zero = size * (safe_div(px_out_zero, px_zero, 1.0) - 1.0) - costs

        trades.append(
            CopyTrade(
                event_id=we.event_id,
                entry_ts=entry_ts,
                px_in=px_in,
                px_out=px_out,
                pnl_usd=pnl,
                pnl_zero_lag_usd=pnl_zero,
                exit_reason=why,
                impact_bps=impact_bps,
            )
        )

    filled = [t for t in trades if t.skipped is None]
    total_pnl = sum(t.pnl_usd for t in filled)
    zero_lag_pnl = sum(t.pnl_zero_lag_usd for t in filled)

    # Survival is only meaningful when the zero-lag baseline made money. If their
    # own entry lost money there is no edge to survive, so report 0.
    survival = safe_div(total_pnl, zero_lag_pnl) if zero_lag_pnl > 0 else 0.0
    survival = max(0.0, min(2.0, survival))

    return CopyResult(
        wallet=wallet,
        lag_s=total_lag,
        size_usd=size,
        copy_pnl_usd=total_pnl,
        copy_win_rate=mean([1.0 if t.pnl_usd > 0 else 0.0 for t in filled]),
        copy_max_dd=max_drawdown(cumsum([t.pnl_usd for t in filled])),
        capital_req_usd=size,  # sequential sizing; concurrency is a v2 refinement
        lag_survival=survival,
        n_trades=len(filled),
        skipped=len(trades) - len(filled),
        not_copyable=survival < float(cfg.get("min_lag_survival", 0.30)),
        trades=tuple(trades),
    )


def sweep_lag(
    wallet: str,
    wallet_events: list[WalletEvent],
    events: dict[str, EventRecord],
    frames: dict[str, pd.DataFrame],
    settings: Settings,
    *,
    size_usd: float | None = None,
) -> list[dict[str, float]]:
    """PnL vs latency curve. Tells you what infrastructure spend the edge justifies."""
    out: list[dict[str, float]] = []
    for lag in settings.simulate.get("lag_sweep_s", [5, 15, 45, 120]):
        result = simulate_copy(
            wallet, wallet_events, events, frames, settings, lag_s=float(lag), size_usd=size_usd
        )
        out.append(
            {
                "lag_s": float(lag),
                "copy_pnl_usd": round(result.copy_pnl_usd, 4),
                "win_rate": round(result.copy_win_rate, 4),
                "lag_survival": round(result.lag_survival, 4),
            }
        )
    return out
