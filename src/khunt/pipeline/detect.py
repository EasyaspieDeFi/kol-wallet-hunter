"""Pump-window detection.

Two anchors are kept separate throughout and never collapsed into one
"earliness" number:

    mention_ts     - when the KOL posted
    pump_start_ts  - when price actually left the base

Buying before the mention implies information access; buying after the mention
but before the pump is the fast-follower cohort, and that is the only cohort a
copier can actually be. One combined number makes an insider and a fast bot look
identical, which defeats the purpose of the system.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from ..lib.timeutil import UTC, to_utc
from ..models import PumpWindow
from .candles import synthetic_ratio


def _reject(reason: str, ts: datetime, scan: list[dict[str, Any]], ratio: float = 0.0) -> PumpWindow:
    return PumpWindow(
        base_ts=ts,
        pump_start_ts=ts,
        pump_peak_ts=ts,
        peak_mult=0.0,
        window_vol_usd=0.0,
        confirmed=False,
        synthetic_ratio=ratio,
        reject_reason=reason,
        scan=tuple(scan),
    )


def sustain_minutes(df: pd.DataFrame, peak_ts: pd.Timestamp, peak_price: float, frac: float) -> int:
    """How many consecutive minutes from the peak price stayed >= frac * peak.

    This is what separates a real move from a one-candle wick or a wash trade:
    a wick prints the multiple and gives it all back inside 60 seconds.
    """
    if peak_price <= 0:
        return 0
    threshold = peak_price * frac
    forward = df.loc[df.index >= peak_ts, "c"]
    held = 0
    for value in forward:
        if float(value) >= threshold:
            held += 1
        else:
            break
    return held


def detect_pump(
    df: pd.DataFrame,
    cfg: dict[str, Any],
    *,
    mention_ts: datetime | None = None,
    liquidity_usd: float | None = None,
) -> PumpWindow:
    """Scan for the largest qualifying pump window. Always returns a PumpWindow.

    A rejected event carries `confirmed=False` plus `reject_reason` rather than
    None, so the reason survives into the DB and the report. Silent drops are how
    a corpus quietly shrinks without anyone noticing.
    """
    scan: list[dict[str, Any]] = []
    fallback_ts = to_utc(mention_ts) if mention_ts else None

    if df.empty:
        return _reject("no_candles", fallback_ts or datetime.fromtimestamp(0, tz=UTC), scan, 1.0)

    anchor_default = fallback_ts or df.index[0].to_pydatetime()

    ratio = synthetic_ratio(df)
    if ratio > float(cfg.get("max_synthetic_ratio", 0.30)):
        return _reject(f"synthetic_ratio={ratio:.2f}", anchor_default, scan, ratio)

    min_liquidity = float(cfg.get("min_liquidity_usd", 5000.0))
    if liquidity_usd is not None and liquidity_usd < min_liquidity:
        return _reject(f"liquidity_usd={liquidity_usd:.0f}<{min_liquidity:.0f}", anchor_default, scan, ratio)

    vol_window = int(cfg.get("vol_window_min", 60))
    vol_mult = float(cfg.get("vol_mult", 5.0))
    max_window = int(cfg.get("max_window_min", 60))
    min_window_vol = float(cfg.get("min_window_vol_usd", 10000.0))
    min_multiple = float(cfg.get("min_multiple", 2.0))
    min_sustain = int(cfg.get("min_sustain_min", 3))
    sustain_frac = float(cfg.get("sustain_frac", 0.70))
    base_lookback = int(cfg.get("base_lookback_min", 30))

    # Candidate starts are volume anomalies. This bounds an otherwise O(n*W) scan
    # and encodes the prior that a real pump is bought, not drifted into.
    vol_med = df["v_usd"].rolling(vol_window, min_periods=10).median().clip(lower=1.0)
    spikes = df.index[df["v_usd"] >= vol_mult * vol_med]
    if len(spikes) == 0:
        return _reject("no_volume_spike", anchor_default, scan, ratio)

    best: dict[str, Any] | None = None
    for start in spikes:
        window = df.loc[start : start + timedelta(minutes=max_window)]
        if window.empty:
            continue
        window_vol = float(window["v_usd"].sum())
        # Price expansion is measured from the local base before the volume
        # anomaly, not necessarily the close of the spike candle itself. A
        # one-candle wick has its peak on the spike candle, so using the spike
        # close as the base would incorrectly make the multiple 1.0.
        pre_base = df.loc[start - timedelta(minutes=base_lookback) : start, "c"]
        start_price = float(pre_base.min() if not pre_base.empty else df.at[start, "c"])
        if start_price <= 0:
            continue
        peak_ts = window["c"].idxmax()
        peak_price = float(window.at[peak_ts, "c"])
        mult = peak_price / start_price

        record = {
            "start": start.isoformat(),
            "peak": peak_ts.isoformat(),
            "mult": round(mult, 4),
            "window_vol_usd": round(window_vol, 2),
        }
        if window_vol < min_window_vol:
            record["verdict"] = "below_volume_floor"
        elif mult < min_multiple:
            record["verdict"] = "below_multiple"
        else:
            held = sustain_minutes(df, peak_ts, peak_price, sustain_frac)
            record["sustain_min"] = held
            if held < min_sustain:
                record["verdict"] = "peak_not_sustained"
            else:
                record["verdict"] = "candidate"
                if best is None or mult > best["mult"]:
                    best = {
                        "start": start,
                        "peak": peak_ts,
                        "mult": mult,
                        "vol": window_vol,
                        "sustain": held,
                    }
        scan.append(record)

    if best is None:
        verdicts = {r.get("verdict") for r in scan}
        if "peak_not_sustained" in verdicts:
            reason = "peak_not_sustained"
        elif verdicts == {"below_volume_floor"}:
            reason = "below_volume_floor"
        else:
            reason = "no_qualifying_window"
        return _reject(reason, anchor_default, scan, ratio)

    # Anchor the start at the true base: the local minimum in the window before
    # the spike. The spike minute is where volume arrived, not where price left.
    lookback_start = best["start"] - timedelta(minutes=base_lookback)
    pre = df.loc[lookback_start : best["start"], "c"]
    base_ts = pre.idxmin() if not pre.empty else best["start"]
    base_price = float(df.at[base_ts, "c"])
    peak_price = float(df.at[best["peak"], "c"])
    peak_mult = peak_price / base_price if base_price > 0 else best["mult"]

    return PumpWindow(
        base_ts=base_ts.to_pydatetime(),
        pump_start_ts=base_ts.to_pydatetime(),
        pump_peak_ts=best["peak"].to_pydatetime(),
        peak_mult=peak_mult,
        window_vol_usd=best["vol"],
        confirmed=True,
        sustain_min=int(best["sustain"]),
        synthetic_ratio=ratio,
        scan=tuple(scan),
    )
