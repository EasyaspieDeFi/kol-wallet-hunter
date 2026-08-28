"""Detection: one positive and the five synthetic negatives that must be rejected."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import pytest

from fixtures import synthetic  # noqa: F401  (tests/ is on sys.path via conftest)
from khunt.lib.timeutil import UTC, iso
from khunt.models import Candle
from khunt.pipeline.candles import to_frame
from khunt.pipeline.detect import detect_pump

BASE = synthetic.T0


def series(points, *, volume=300.0):
    return to_frame(
        [
            Candle(ts=BASE + timedelta(minutes=i), o=p, h=p * 1.01, l=p * 0.99, c=p, v_usd=v, trades=5)
            for i, (p, v) in enumerate(points)
        ]
    )


def flat(n=200, price=0.001, volume=300.0):
    return [(price, volume) for _ in range(n)]


@pytest.fixture
def cfg(settings):
    return {**settings.detect, "max_synthetic_ratio": 0.30}


def test_detects_a_real_three_x_pump(cfg):
    points = flat(140) + [(0.001 * (1 + 2.0 * i / 20), 9000.0) for i in range(1, 21)] + flat(80, 0.00276, 2500.0)
    window = detect_pump(series(points), cfg)

    assert window.confirmed, window.reject_reason
    assert window.peak_mult == pytest.approx(3.0, rel=0.15)
    assert window.sustain_min >= cfg["min_sustain_min"]
    assert window.pump_start_ts < window.pump_peak_ts


def test_rejects_a_slow_grind(cfg):
    """3x over 20 hours with no volume anomaly is not a pump."""
    points = [(0.001 * (1 + 2.0 * i / 1200), 320.0) for i in range(1200)]
    window = detect_pump(series(points), cfg)

    assert not window.confirmed
    assert window.reject_reason in ("no_volume_spike", "no_qualifying_window")


def test_rejects_a_single_candle_wick(cfg):
    """A wash trade prints the multiple and gives it all back inside a minute."""
    points = flat(140) + [(0.004, 40000.0)] + flat(80)
    window = detect_pump(series(points), cfg)

    assert not window.confirmed
    assert window.reject_reason == "peak_not_sustained"


def test_rejects_a_gap_riddled_series(cfg):
    """Mostly forward-filled data cannot support a claim about sub-minute timing."""
    candles = [
        Candle(ts=BASE + timedelta(minutes=i * 10), o=0.001, h=0.001, l=0.001, c=0.001, v_usd=300.0)
        for i in range(60)
    ]
    window = detect_pump(to_frame(candles), cfg)

    assert not window.confirmed
    assert window.reject_reason.startswith("synthetic_ratio")


def test_rejects_a_flat_series(cfg):
    window = detect_pump(series(flat(300)), cfg)

    assert not window.confirmed
    assert window.reject_reason in ("no_volume_spike", "no_qualifying_window")


def test_rejects_thin_liquidity(cfg):
    points = flat(140) + [(0.001 * (1 + 2.0 * i / 20), 9000.0) for i in range(1, 21)] + flat(80, 0.00276, 2500.0)
    window = detect_pump(series(points), cfg, liquidity_usd=100.0)

    assert not window.confirmed
    assert "liquidity_usd" in window.reject_reason


def test_picks_the_larger_of_two_pumps(cfg):
    small = [(0.001 * (1 + 1.2 * i / 15), 9000.0) for i in range(1, 16)]
    big = [(0.001 * (1 + 4.0 * i / 20), 12000.0) for i in range(1, 21)]
    points = flat(120) + small + flat(60, 0.0022, 400.0) + big + flat(80, 0.005, 3000.0)
    window = detect_pump(series(points), cfg)

    assert window.confirmed, window.reject_reason
    assert window.peak_mult > 3.0


def test_empty_series_is_rejected_not_crashed(cfg):
    window = detect_pump(pd.DataFrame(), cfg)

    assert not window.confirmed
    assert window.reject_reason == "no_candles"


def test_explain_scan_is_populated(cfg):
    points = flat(140) + [(0.001 * (1 + 2.0 * i / 20), 9000.0) for i in range(1, 21)] + flat(80, 0.00276, 2500.0)
    window = detect_pump(series(points), cfg)

    assert window.scan, "scan trace must be populated for --explain"
    assert any(entry["verdict"] == "candidate" for entry in window.scan)
    assert all("start" in entry and "mult" in entry for entry in window.scan)


def test_frame_marks_forward_filled_minutes_as_synthetic():
    candles = [
        Candle(ts=BASE, o=1, h=1, l=1, c=1, v_usd=10),
        Candle(ts=BASE + timedelta(minutes=5), o=2, h=2, l=2, c=2, v_usd=10),
    ]
    df = to_frame(candles)

    assert len(df) == 6
    assert df["synthetic"].sum() == 4
    assert iso(df.index[0].to_pydatetime()) == iso(BASE.replace(tzinfo=UTC))
