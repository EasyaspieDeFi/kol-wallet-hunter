"""Shared fixtures. The whole suite runs offline with zero API keys."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures import synthetic  # noqa: E402
from khunt.cache import ApiCache  # noqa: E402
from khunt.config import load_settings  # noqa: E402
from khunt.db import open_db  # noqa: E402
from khunt.models import CacheMode  # noqa: E402
from khunt.providers.base import HttpTransport  # noqa: E402
from khunt.providers.registry import build_registry  # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", default=False, help="run tests that hit real provider APIs")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="needs --live and real API keys")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def settings():
    """Config with credential loading DISABLED, so the suite cannot read secrets."""
    return load_settings(load_credentials=False)


@pytest.fixture
def events_yaml(tmp_path: Path) -> Path:
    path = tmp_path / "events.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "defaults": {"lookback_hours": 24, "forward_hours": 168},
                "events": [
                    {
                        "id": event_id,
                        "mint": synthetic.event_mint(event_id),
                        "mention_ts": synthetic.event_anchor(event_id).isoformat().replace("+00:00", "Z"),
                        "kol": "@fixture_kol",
                    }
                    for event_id in synthetic.EVENT_IDS
                ],
            },
            sort_keys=False,
        ),
        encoding="utf8",
    )
    return path


def _record_fetch(self, url, method, params, json_body, headers, provider):
    """Stand-in for HttpTransport._fetch used only while building fixtures."""
    endpoint = _record_fetch.endpoint_hint.get(id(self), "")
    return synthetic.respond(provider, endpoint, params, json_body, url)


_record_fetch.endpoint_hint = {}


@pytest.fixture
def recorded_db(tmp_path: Path, settings, events_yaml, monkeypatch):
    """A DB whose api_cache was populated by driving the real adapters.

    Keys are produced by the production code path, so a later replay run cannot
    miss due to a hand-written key drifting from the adapter.
    """
    from khunt.pipeline.run import run_pipeline

    db_path = tmp_path / "fixture.sqlite"
    conn = open_db(db_path)
    cache = ApiCache(conn, CacheMode.RECORD)

    def patched(self, provider, endpoint, *, url=None, method="GET", params=None, json_body=None, headers=None):
        cache_key = {"method": method, "url": url, "params": params or {}, "json": json_body or {}}
        hit = self.cache.get(provider, endpoint, cache_key)
        if hit is not None:
            return hit
        body = synthetic.respond(provider, endpoint, params, json_body, url or endpoint)
        self.cache.put(provider, endpoint, cache_key, body)
        self.calls += 1
        return body

    monkeypatch.setattr(HttpTransport, "request", patched)
    registry = build_registry(settings, cache)
    run_pipeline(conn, settings, registry, cache, events_yaml, tmp_path / "record-out")
    base_mod = __import__("khunt.providers.base", fromlist=["TokenResolver", "TradeSource"])
    registry.typed("token_resolver", base_mod.TokenResolver).search("MOON")
    registry.typed("trade_source", base_mod.TradeSource).trades(
        synthetic.event_mint("evt_001"),
        synthetic.event_anchor("evt_001") - __import__("datetime").timedelta(hours=24),
        synthetic.event_anchor("evt_001"),
    )
    monkeypatch.undo()
    return db_path


@pytest.fixture
def replay_env(recorded_db, settings):
    """Replay-mode (conn, registry, cache). Any network attempt raises."""
    conn = open_db(recorded_db)
    cache = ApiCache(conn, CacheMode.REPLAY)
    registry = build_registry(settings, cache)
    return conn, registry, cache, settings
