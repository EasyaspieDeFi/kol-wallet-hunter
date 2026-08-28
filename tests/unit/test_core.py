"""Unit coverage for lib/, cache replay semantics, resolution and scoring."""

from __future__ import annotations

from datetime import timedelta

import pytest

from fixtures import synthetic
from khunt.cache import ApiCache, params_hash, scrub
from khunt.db import open_db
from khunt.errors import ReplayCacheMiss
from khunt.lib.graph import UnionFind, cluster_wallets
from khunt.lib.solana import b58encode, find_pubkeys, is_valid_pubkey, shorten
from khunt.lib.stats import cv, iqr, max_drawdown, norm, shrink, sigmoid, zscore
from khunt.lib.timeutil import NaiveDatetimeError, iso, parse_duration, parse_ts, to_utc
from khunt.models import CacheMode, EventRecord, EventStatus, WalletContext, WalletEvent
from khunt.pipeline.resolve import extract_cashtag, parse_mint_from_url
from khunt.pipeline.score import score_wallets

# --------------------------------------------------------------------------- #
# timeutil
# --------------------------------------------------------------------------- #


def test_naive_datetime_is_rejected():
    from datetime import datetime

    with pytest.raises(NaiveDatetimeError):
        to_utc(datetime(2026, 1, 1))


@pytest.mark.parametrize(
    "raw",
    ["2026-07-14T18:32:11Z", "2026-07-14T18:32:11+00:00", 1752517931, 1752517931000],
)
def test_parse_ts_accepts_iso_and_epoch(raw):
    assert to_utc(parse_ts(raw)).tzinfo is not None


def test_iso_is_second_precision_for_byte_stable_reports():
    assert iso(parse_ts("2026-07-14T18:32:11.987654Z")) == "2026-07-14T18:32:11Z"


@pytest.mark.parametrize(("text", "seconds"), [("45s", 45), ("24h", 86400), ("7d", 604800), ("90", 90)])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == timedelta(seconds=seconds)


# --------------------------------------------------------------------------- #
# solana
# --------------------------------------------------------------------------- #


def test_pubkey_validation_round_trips():
    address = synthetic.addr("check")
    assert is_valid_pubkey(address)
    assert not is_valid_pubkey("not-a-key")
    assert not is_valid_pubkey("0OIl" * 10)  # base58 excludes these glyphs


def test_find_pubkeys_extracts_from_prose():
    address = synthetic.addr("in-text")
    found = find_pubkeys(f"aping {address} right now, do not fade")
    assert found == [address]


def test_b58encode_pads_leading_zero_bytes():
    assert b58encode(b"\x00\x00" + b"\x01" * 30).startswith("11")


def test_shorten_is_display_only():
    assert shorten("ABCDEFGHIJKLMNOP", 4) == "ABCD…MNOP"


# --------------------------------------------------------------------------- #
# stats
# --------------------------------------------------------------------------- #


def test_shrinkage_lies_between_raw_and_prior():
    prior, alpha = 0.02, 20.0
    lucky = shrink(3, 3, alpha, prior)      # 3-for-3
    grinder = shrink(40, 50, alpha, prior)  # 40-of-50

    assert prior < lucky < 1.0
    assert grinder > lucky, "a small perfect sample must not outrank a large good one"


def test_score_stays_in_unit_interval():
    for x in (-1e9, -3.0, 0.0, 3.0, 1e9, float("nan")):
        assert 0.0 <= sigmoid(x) <= 1.0


def test_zscore_is_clamped_so_one_outlier_cannot_dominate():
    assert zscore(1e12, [0.0, 1.0, 2.0, 3.0]) == 4.0


def test_norm_clamps_and_survives_none():
    assert norm(7200, 3600) == 1.0
    assert norm(-5, 3600) == 0.0
    assert norm(None, 3600) == 0.0


def test_cv_is_zero_for_identical_sizes():
    assert cv([500.0, 500.0, 500.0]) == 0.0
    assert cv([100.0, 900.0]) > 0.5


def test_iqr_and_drawdown():
    assert iqr([1, 2, 3, 4, 5]) == pytest.approx(2.0)
    assert max_drawdown([0, 10, 4, 12, 2]) == pytest.approx(10.0)


# --------------------------------------------------------------------------- #
# graph
# --------------------------------------------------------------------------- #


def test_union_find_representative_is_stable_regardless_of_order():
    a, b, c = "aaa", "bbb", "ccc"
    forward, backward = UnionFind([a, b, c]), UnionFind([c, b, a])
    forward.union(a, b)
    forward.union(b, c)
    backward.union(c, b)
    backward.union(b, a)

    assert forward.groups() == backward.groups()


def test_shared_funder_merges_wallets():
    wallets = ["w1", "w2", "w3"]
    assignment = cluster_wallets(
        wallets,
        funder_of={"w1": "f1", "w2": "f1", "w3": "f2"},
        funded_at={"w1": 0.0, "w2": 100.0, "w3": 0.0},
        shared_events={},
        same_funder_window_s=3600.0,
        cooccur_min_events=3,
        cooccur_median_dt_s=30.0,
    )
    assert assignment["w1"] == assignment["w2"]
    assert assignment["w3"] != assignment["w1"]


def test_cooccurrence_requires_tight_timing():
    loose = cluster_wallets(
        ["w1", "w2"], funder_of={}, funded_at={},
        shared_events={("w1", "w2"): [600.0, 700.0, 800.0]},
        same_funder_window_s=3600.0, cooccur_min_events=3, cooccur_median_dt_s=30.0,
    )
    tight = cluster_wallets(
        ["w1", "w2"], funder_of={}, funded_at={},
        shared_events={("w1", "w2"): [2.0, 3.0, 1.0]},
        same_funder_window_s=3600.0, cooccur_min_events=3, cooccur_median_dt_s=30.0,
    )
    assert loose["w1"] != loose["w2"]
    assert tight["w1"] == tight["w2"]


# --------------------------------------------------------------------------- #
# cache
# --------------------------------------------------------------------------- #


def test_replay_miss_raises_and_never_falls_through(tmp_path):
    cache = ApiCache(open_db(tmp_path / "c.sqlite"), CacheMode.REPLAY)
    with pytest.raises(ReplayCacheMiss) as exc:
        cache.require("bitquery", "trades", {"mint": "X"})
    assert "never falls back to the network" in str(exc.value)


def test_transport_in_replay_mode_does_not_touch_the_network(tmp_path):
    from khunt.providers.base import HttpTransport

    transport = HttpTransport(ApiCache(open_db(tmp_path / "c.sqlite"), CacheMode.REPLAY))

    def explode(*args, **kwargs):
        raise AssertionError("replay mode attempted a network call")

    transport._fetch = explode
    with pytest.raises(ReplayCacheMiss):
        transport.request("birdeye", "defi/ohlcv", url="https://example.invalid", params={"a": 1})


def test_credentials_never_enter_the_cache_key():
    assert scrub({"api_key": "secret", "mint": "M"}) == {"mint": "M"}
    assert params_hash({"api_key": "a", "mint": "M"}) == params_hash({"api_key": "b", "mint": "M"})


def test_cache_round_trip_and_export(tmp_path):
    cache = ApiCache(open_db(tmp_path / "c.sqlite"), CacheMode.RECORD)
    cache.put("dexscreener", "search", {"q": "MOON"}, {"pairs": [1, 2]})

    assert cache.get("dexscreener", "search", {"q": "MOON"}) == {"pairs": [1, 2]}
    exported = cache.export()
    assert exported[0]["body"] == {"pairs": [1, 2]}
    assert "body" in exported[0] and isinstance(exported[0]["body"], dict), "fixtures must be reviewable JSON"


# --------------------------------------------------------------------------- #
# resolution
# --------------------------------------------------------------------------- #


def test_cashtag_extraction():
    assert extract_cashtag("send it on $MOON now") == "MOON"
    assert extract_cashtag("no ticker here") is None


def test_mint_is_parsed_from_known_explorer_urls():
    mint = synthetic.MINT
    assert parse_mint_from_url(f"https://dexscreener.com/solana/{mint}") == mint
    assert parse_mint_from_url(f"https://pump.fun/coin/{mint}") == mint
    assert parse_mint_from_url("https://example.com/whatever") is None


def test_explicit_mint_beats_everything(settings, tmp_path):
    from khunt.pipeline.resolve import resolve_mint
    from khunt.providers.registry import build_registry

    registry = build_registry(settings, ApiCache(open_db(tmp_path / "c.sqlite"), CacheMode.REPLAY))
    result = resolve_mint(registry, settings, text=f"buying $MOON {synthetic.MINT}")

    assert result.mint == synthetic.MINT
    assert result.confidence == 1.0
    assert result.method == "explicit_mint"


# --------------------------------------------------------------------------- #
# scoring gates
# --------------------------------------------------------------------------- #


def _event(event_id: str) -> EventRecord:
    return EventRecord(
        id=event_id, mint=synthetic.event_mint(event_id),
        status=EventStatus.CONFIRMED, pump_start_ts=synthetic.event_anchor(event_id),
    )


def _wallet_events(wallet: str, n: int) -> list[WalletEvent]:
    return [
        WalletEvent(
            wallet=wallet, event_id=synthetic.EVENT_IDS[i],
            first_buy_ts=synthetic.event_anchor(synthetic.EVENT_IDS[i]) - timedelta(minutes=30),
            lead_vs_pump_s=1800, n_buys=1, buy_usd=1000.0, entry_vwap=0.001,
            realized_roi=1.5, peak_roi=2.0, capture_ratio=0.75,
        )
        for i in range(n)
    ]


def test_unenriched_wallet_is_excluded_not_scored_optimistically(settings):
    events = {e: _event(e) for e in synthetic.EVENT_IDS}
    wallet_events = _wallet_events("w_unenriched", 4)
    contexts = {"w_unenriched": WalletContext(address="w_unenriched")}  # denominator is None

    scores, excluded = score_wallets("run_x", wallet_events, contexts, events, settings)

    assert scores == []
    assert "base rate not enriched" in excluded["w_unenriched"]


def test_infrastructure_wallet_is_excluded(settings):
    events = {e: _event(e) for e in synthetic.EVENT_IDS}
    wallet_events = _wallet_events("w_infra", 4)
    contexts = {"w_infra": WalletContext(address="w_infra", distinct_tokens_bought=10, is_infrastructure=True)}

    scores, excluded = score_wallets("run_x", wallet_events, contexts, events, settings)

    assert scores == []
    assert excluded["w_infra"] == "infrastructure"


def test_wallet_below_min_events_is_excluded(settings):
    events = {e: _event(e) for e in synthetic.EVENT_IDS}
    wallet_events = _wallet_events("w_thin", 2)
    contexts = {"w_thin": WalletContext(address="w_thin", distinct_tokens_bought=10)}

    scores, excluded = score_wallets("run_x", wallet_events, contexts, events, settings)

    assert scores == []
    assert "need 3" in excluded["w_thin"]


def test_cluster_dedup_collapses_siblings_to_one_row(settings):
    events = {e: _event(e) for e in synthetic.EVENT_IDS}
    wallet_events = _wallet_events("w_a", 4) + _wallet_events("w_b", 4)
    contexts = {
        "w_a": WalletContext(address="w_a", distinct_tokens_bought=10, cluster_id="cl1", cluster_size=2),
        "w_b": WalletContext(address="w_b", distinct_tokens_bought=10, cluster_id="cl1", cluster_size=2),
    }

    scores, _ = score_wallets("run_x", wallet_events, contexts, events, settings)

    assert len(scores) == 1, "one operator's wallets must not occupy two ranks"
    assert scores[0].cluster_size == 2
    assert scores[0].rank == 1
    assert 0.0 <= scores[0].score <= 1.0
    assert set(scores[0].components) == {"raw", "z", "weighted_sum"}, "score must be decomposable"
