"""End-to-end pipeline in replay mode, plus determinism and provider contracts."""

from __future__ import annotations

import hashlib

import pytest

from fixtures import synthetic
from khunt.models import CacheMode, EventStatus, WalletClass
from khunt.pipeline.run import run_pipeline
from khunt.providers.base import CandleSource, PairSource, TokenResolver, TradeSource
from khunt.providers.registry import CAPABILITY_ABC, PROVIDER_CLASSES


def test_full_run_offline_in_replay_mode(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    assert cache.mode is CacheMode.REPLAY

    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    confirmed = [e for e in result.events if e.status is EventStatus.CONFIRMED]
    assert len(confirmed) == len(synthetic.EVENT_IDS), [e.reject_reason for e in result.events]
    assert registry.transport.calls == 0, "replay mode must make zero network calls"
    assert result.scores, "fixture corpus should produce at least one ranked wallet"


def test_report_artifacts_are_written(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")
    out = result.out_dir

    for name in ("report.md", "wallets.csv", "events.csv", "run.json"):
        assert (out / name).exists(), name
    assert (out / "evidence").is_dir()

    report = (out / "report.md").read_text(encoding="utf8")
    assert "# KOL-Pump Wallet Report" in report
    assert "Statistical warning" in report, "a 4-event corpus must carry the noise warning"
    assert "Caveats" in report

    evidence = list((out / "evidence").glob("*.md"))
    assert evidence, "every ranked wallet needs an evidence card"
    card = evidence[0].read_text(encoding="utf8")
    assert "Why this classification" in card and "Score components" in card


def test_run_is_deterministic(replay_env, events_yaml, tmp_path):
    """Same fixtures twice -> identical wallets.csv. Guards against hidden state."""
    conn, registry, cache, settings = replay_env
    pinned = synthetic.MENTION_TS

    first = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "a", now=pinned)
    second = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "b", now=pinned)

    assert first.run_id == second.run_id
    digest = lambda p: hashlib.sha256((p / "wallets.csv").read_bytes()).hexdigest()  # noqa: E731
    assert digest(first.out_dir) == digest(second.out_dir)
    assert (first.out_dir / "report.md").read_text() == (second.out_dir / "report.md").read_text()


def test_infrastructure_is_filtered_from_buyers(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    wallets = {row["wallet"] for row in conn.execute("SELECT wallet FROM wallet_event")}
    assert synthetic.ROUTER not in wallets, "a known router reached the buyer table"
    assert all(s.wallet != synthetic.ROUTER for s in result.scores)


def test_selective_wallets_outrank_indiscriminate_ones(replay_env, events_yaml, tmp_path):
    """The base-rate correction is the point: breadth must not beat precision."""
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    ranked = {s.wallet: s for s in result.scores}
    alpha_ranked = [w for w in synthetic.ALPHA if w in ranked]
    assert alpha_ranked, "selective fixture wallets should be ranked"

    for wallet in alpha_ranked:
        assert ranked[wallet].base_rate_denom is not None
        assert ranked[wallet].precision_shrunk > 0.0
        # Noise wallets buy 300 tokens; alpha buy 12. If a noise wallet ranked,
        # it must score below the selective ones.
        for other in synthetic.NOISE:
            if other in ranked:
                assert ranked[wallet].score >= ranked[other].score


def test_wallets_csv_exposes_every_score_component(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    header = (result.out_dir / "wallets.csv").read_text(encoding="utf8").splitlines()[0]
    for column in ("precision_shrunk", "base_rate_denom", "lag_survival", "wallet_class", "cluster_id"):
        assert column in header


def test_copy_simulation_reports_lag_survival(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    for score in result.scores:
        assert score.lag_survival is not None
        assert 0.0 <= score.lag_survival <= 2.0


def test_classification_never_silently_promotes_an_insider(replay_env, events_yaml, tmp_path):
    conn, registry, cache, settings = replay_env
    result = run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "out")

    report = (result.out_dir / "report.md").read_text(encoding="utf8")
    if any(s.wallet_class is WalletClass.LIKELY_INSIDER for s in result.scores):
        assert "NOT copy targets" in report


# --------------------------------------------------------------------------- #
# provider contracts
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("name", sorted(PROVIDER_CLASSES))
def test_every_provider_implements_a_declared_capability(name, settings, tmp_path):
    from khunt.cache import ApiCache
    from khunt.db import open_db
    from khunt.providers.base import HttpTransport

    provider = PROVIDER_CLASSES[name](
        settings, HttpTransport(ApiCache(open_db(tmp_path / "c.sqlite"), CacheMode.REPLAY))
    )
    capabilities = [cap for cap, abc in CAPABILITY_ABC.items() if isinstance(provider, abc)]

    assert capabilities, f"{name} implements no capability ABC"
    assert provider.name == name
    # Keyless providers declare env_key None; keyed ones must name their variable.
    assert provider.env_key is None or provider.env_key.endswith("_API_KEY")


def test_configured_capability_chains_reference_real_providers(settings):
    for capability, chain in settings.providers.items():
        assert capability in CAPABILITY_ABC, f"unknown capability {capability}"
        for name in chain:
            assert name in PROVIDER_CLASSES, f"{capability} references unknown provider {name}"


def test_adapters_parse_their_documented_envelopes(replay_env):
    """Each adapter returns validated models from the recorded fixture bodies."""
    conn, registry, cache, settings = replay_env
    mint = synthetic.event_mint("evt_001")
    anchor = synthetic.event_anchor("evt_001")

    pairs = registry.typed("pair_source", PairSource).pairs_for_mint(mint)
    assert pairs and pairs[0].mint == mint and pairs[0].liquidity_usd > 0

    from datetime import timedelta

    candles = registry.typed("candle_source", CandleSource).candles(
        mint, anchor - timedelta(hours=6), anchor + timedelta(hours=24)
    )
    assert candles and candles[0].ts < candles[-1].ts

    trades = registry.typed("trade_source", TradeSource).trades(
        mint, anchor - timedelta(hours=24), anchor
    )
    assert trades
    assert all(t.wallet and t.sig for t in trades)
    # Owner resolution is the field that must never be silently wrong.
    assert all("owner_unresolved" not in t.flags for t in trades)


def test_resolver_prefers_the_deeper_pair_over_an_impostor(replay_env):
    conn, registry, cache, settings = replay_env
    resolver = registry.typed("token_resolver", TokenResolver)
    candidates = resolver.search("MOON")

    assert len(candidates) >= 2
    assert max(candidates, key=lambda c: c.liquidity_usd).mint == synthetic.MINT
