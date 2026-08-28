"""Candle ingest: fetch across all pairs, stitch bonding curve -> AMM, normalise.

The pump.fun stitch is not cosmetic. Pre-migration the "pair" is a bonding curve
at one address; post-migration it is a Raydium/PumpSwap pool at a different one.
Query only the AMM and the entire earliest cohort — the wallets that actually got
in first — is invisible, and every lead time is biased late by the migration gap.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from ..config import Settings
from ..errors import NoProviderAvailable
from ..lib.timeutil import floor_minute, to_utc
from ..models import Candle, PairInfo
from ..providers.base import CandleSource
from ..providers.registry import Registry

FRAME_COLUMNS = ["o", "h", "l", "c", "v_usd", "trades", "synthetic"]


def fetch_window(
    registry: Registry,
    mint: str,
    anchor_ts: datetime,
    settings: Settings,
    pairs: list[PairInfo] | None = None,
) -> list[Candle]:
    """Fetch candles spanning [anchor - pre_hours, anchor + post_hours]."""
    cfg = settings.candles
    t_from = to_utc(anchor_ts) - timedelta(hours=float(cfg.get("pre_hours", 6)))
    t_to = to_utc(anchor_ts) + timedelta(hours=float(cfg.get("post_hours", 24)))
    interval = str(cfg.get("interval", "1m"))

    source = registry.typed("candle_source", CandleSource, required=False)
    if source is None:
        raise NoProviderAvailable("candle_source unavailable: cannot build a price series")

    series: list[Candle] = []
    curve_pairs = [p for p in (pairs or []) if p.is_bonding_curve]
    amm_pairs = [p for p in (pairs or []) if not p.is_bonding_curve]

    if curve_pairs and amm_pairs:
        series = stitch(
            source.candles(mint, t_from, t_to, interval=interval, pair=curve_pairs[0]),
            source.candles(mint, t_from, t_to, interval=interval, pair=amm_pairs[0]),
        )
    else:
        target = (amm_pairs or curve_pairs or [None])[0]
        series = source.candles(mint, t_from, t_to, interval=interval, pair=target)

    return sorted(series, key=lambda c: c.ts)


def stitch(curve: list[Candle], amm: list[Candle]) -> list[Candle]:
    """Concatenate a bonding-curve series with its post-migration AMM series.

    The migration point is the AMM's first candle: before it, only the curve has
    data. Overlapping minutes resolve to the AMM, which is the venue with real
    liquidity once it exists.
    """
    if not amm:
        return sorted(curve, key=lambda c: c.ts)
    if not curve:
        return sorted(amm, key=lambda c: c.ts)
    migration = min(c.ts for c in amm)
    merged = [c for c in curve if c.ts < migration] + list(amm)
    return sorted(merged, key=lambda c: c.ts)


def to_frame(candles: list[Candle]) -> pd.DataFrame:
    """1-minute UTC-indexed frame with gaps forward-filled and marked synthetic.

    Forward-filling is required for the rolling statistics to mean anything, but
    a filled minute is not an observation — `synthetic` carries that distinction
    through to the rejection ladder, which drops events built mostly from fill.
    """
    if not candles:
        return pd.DataFrame(columns=FRAME_COLUMNS, index=pd.DatetimeIndex([], tz="UTC", name="ts"))

    rows = [
        {
            "ts": floor_minute(c.ts),
            "o": c.o,
            "h": c.h,
            "l": c.l,
            "c": c.c,
            "v_usd": c.v_usd,
            "trades": c.trades,
            "synthetic": bool(c.synthetic),
        }
        for c in candles
    ]
    df = pd.DataFrame(rows).drop_duplicates(subset="ts", keep="last").set_index("ts").sort_index()
    df.index = pd.DatetimeIndex(df.index, tz="UTC", name="ts")

    full = pd.date_range(df.index.min(), df.index.max(), freq="1min", tz="UTC", name="ts")
    missing = full.difference(df.index)
    df = df.reindex(full)

    df[["o", "h", "l", "c"]] = df[["o", "h", "l", "c"]].ffill()
    df["v_usd"] = df["v_usd"].fillna(0.0)
    df["trades"] = df["trades"].fillna(0).astype(int)
    df["synthetic"] = df["synthetic"].fillna(False).astype(bool)
    if len(missing):
        df.loc[missing, "synthetic"] = True

    # A leading gap has nothing to fill from; those rows are unusable.
    return df.dropna(subset=["c"])


def synthetic_ratio(df: pd.DataFrame) -> float:
    if df.empty:
        return 1.0
    return float(df["synthetic"].mean())


def price_at(df: pd.DataFrame, ts: datetime) -> float | None:
    """Close price of the minute containing `ts`, or the last one before it."""
    if df.empty:
        return None
    target = floor_minute(ts)
    subset = df.loc[df.index <= target]
    if subset.empty:
        return None
    value = float(subset["c"].iloc[-1])
    return value if value > 0 else None


def peak_price_between(df: pd.DataFrame, start: datetime, end: datetime) -> float | None:
    if df.empty:
        return None
    window = df.loc[(df.index >= floor_minute(start)) & (df.index <= floor_minute(end))]
    if window.empty:
        return None
    return float(window["h"].max() or window["c"].max())
