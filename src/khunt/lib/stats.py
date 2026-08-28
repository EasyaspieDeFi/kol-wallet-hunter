"""Scoring math. Pure functions, no I/O, deterministic.

Everything here is deliberately NaN-safe and returns finite floats: a NaN that
reaches the ranking silently sorts a wallet to an arbitrary position, which is
worse than a wrong-but-visible number.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from datetime import datetime

from .timeutil import to_utc


def _finite(values: Iterable[float | None]) -> list[float]:
    out: list[float] = []
    for v in values:
        if v is None:
            continue
        f = float(v)
        if math.isfinite(f):
            out.append(f)
    return out


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if not denominator or not math.isfinite(denominator):
        return default
    result = numerator / denominator
    return result if math.isfinite(result) else default


def mean(values: Iterable[float | None], default: float = 0.0) -> float:
    vals = _finite(values)
    return sum(vals) / len(vals) if vals else default


def median(values: Iterable[float | None], default: float = 0.0) -> float:
    vals = sorted(_finite(values))
    if not vals:
        return default
    mid = len(vals) // 2
    if len(vals) % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2.0


def quantile(values: Iterable[float | None], q: float) -> float:
    """Linear-interpolation quantile. Matches numpy's default method."""
    vals = sorted(_finite(values))
    if not vals:
        return 0.0
    if len(vals) == 1:
        return vals[0]
    pos = q * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def iqr(values: Iterable[float | None]) -> float:
    vals = _finite(values)
    if len(vals) < 2:
        return 0.0
    return quantile(vals, 0.75) - quantile(vals, 0.25)


def stdev(values: Iterable[float | None]) -> float:
    vals = _finite(values)
    if len(vals) < 2:
        return 0.0
    mu = sum(vals) / len(vals)
    return math.sqrt(sum((v - mu) ** 2 for v in vals) / (len(vals) - 1))


def cv(values: Iterable[float | None]) -> float:
    """Coefficient of variation. 0 means every value is identical (bot tell)."""
    vals = _finite(values)
    if not vals:
        return 0.0
    mu = sum(vals) / len(vals)
    if abs(mu) < 1e-12:
        return 0.0
    return stdev(vals) / abs(mu)


def winsor(value: float | None, low: float, high: float, default: float = 0.0) -> float:
    if value is None or not math.isfinite(float(value)):
        return default
    return max(low, min(high, float(value)))


def norm(value: float | None, cap: float, default: float = 0.0) -> float:
    """Map a magnitude onto [0, 1] by a hard cap. Negatives clamp to 0."""
    if value is None or cap <= 0:
        return default
    v = float(value)
    if not math.isfinite(v):
        return default
    return max(0.0, min(1.0, v / cap))


def norm_log(value: float | None, cap: float = 1e7) -> float:
    """Log-scaled [0,1]. Used where the raw quantity spans orders of magnitude."""
    if value is None:
        return 0.0
    v = max(0.0, float(value))
    if not math.isfinite(v) or cap <= 1:
        return 0.0
    return max(0.0, min(1.0, math.log1p(v) / math.log1p(cap)))


def zscore(value: float, population: Sequence[float]) -> float:
    """Z-score against an explicit population, clamped to +/-4 sigma.

    Clamping matters: one wallet with a 400x ROI would otherwise dominate the
    weighted sum outright and turn the ranking into a single-outlier detector.
    """
    pop = _finite(population)
    if len(pop) < 2:
        return 0.0
    sd = stdev(pop)
    if sd < 1e-12:
        return 0.0
    return winsor((float(value) - mean(pop)) / sd, -4.0, 4.0)


def shrink(hits: float, denominator: float, alpha: float, prior: float) -> float:
    """Bayesian shrinkage toward the population prior.

    3-for-3 must not outrank 40-of-50. With alpha=20, prior=0.02:
      3/3   -> (3 + 0.4) / (3 + 20)   = 0.148
      40/50 -> (40 + 0.4) / (50 + 20) = 0.577
    """
    denom = max(0.0, float(denominator)) + alpha
    if denom <= 0:
        return prior
    return (max(0.0, float(hits)) + alpha * prior) / denom


def sigmoid(x: float) -> float:
    """Numerically stable logistic. Guarantees a finite value in (0, 1)."""
    if not math.isfinite(x):
        return 0.5
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-min(x, 60.0)))
    ex = math.exp(max(x, -60.0))
    return ex / (1.0 + ex)


def ewma_weight(timestamps: Iterable[datetime], now: datetime, halflife_days: float) -> float:
    """Recency weight in (0, 1]: 1.0 for activity right now, 0.5 at one halflife."""
    stamps = [to_utc(t) for t in timestamps if t is not None]
    if not stamps or halflife_days <= 0:
        return 0.0
    ref = to_utc(now)
    weights = [0.5 ** (max(0.0, (ref - t).total_seconds() / 86400.0) / halflife_days) for t in stamps]
    return max(0.0, min(1.0, sum(weights) / len(weights)))


def max_drawdown(equity_curve: Sequence[float]) -> float:
    """Largest peak-to-trough decline of a cumulative PnL curve. Non-negative."""
    curve = _finite(equity_curve)
    if not curve:
        return 0.0
    peak, worst = curve[0], 0.0
    for point in curve:
        peak = max(peak, point)
        worst = max(worst, peak - point)
    return worst


def cumsum(values: Iterable[float]) -> list[float]:
    total, out = 0.0, []
    for v in _finite(values):
        total += v
        out.append(total)
    return out
