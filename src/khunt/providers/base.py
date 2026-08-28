"""Provider ABCs and the HTTP transport that enforces the cache-mode contract.

Adding a provider means implementing one of these ABCs and adding a fixture.
It must not mean touching the pipeline — that is the whole point of the split,
given that every endpoint shape below is expected to drift.
"""

from __future__ import annotations

from abc import abstractmethod
from datetime import datetime
from typing import Any

from ..cache import ApiCache
from ..config import USER_AGENT, Settings
from ..errors import ProviderError, ProviderSchemaError, ProviderUnavailable
from ..models import (
    CacheMode,
    Candle,
    FundingInfo,
    PairInfo,
    ProviderContract,
    Side,
    Swap,
    TokenCandidate,
    TokenInfo,
    WalletHistoryStats,
)

__all__ = [
    "CandleSource",
    "FundingSource",
    "HttpTransport",
    "Provider",
    "TradeSource",
    "TokenResolver",
    "WalletHistorySource",
]


class HttpTransport:
    """Cache-aware HTTP. The only place this package may touch the network.

    In REPLAY mode `httpx` is never imported and no socket is opened: a miss
    raises `ReplayCacheMiss`. That is what makes "the offline suite cannot
    silently hit the internet" a structural property rather than a convention.
    """

    def __init__(self, cache: ApiCache, *, timeout: float = 30.0, max_retries: int = 3) -> None:
        self.cache = cache
        self.timeout = timeout
        self.max_retries = max_retries
        self.calls = 0

    @property
    def mode(self) -> CacheMode:
        return self.cache.mode

    def request(
        self,
        provider: str,
        endpoint: str,
        *,
        url: str | None = None,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        # `cache_key` deliberately excludes headers: credentials live there.
        cache_key = {"method": method, "url": url, "params": params or {}, "json": json_body or {}}

        if self.mode is CacheMode.REPLAY:
            return self.cache.require(provider, endpoint, cache_key)

        hit = self.cache.get(provider, endpoint, cache_key)
        if hit is not None:
            return hit

        body = self._fetch(url or endpoint, method, params, json_body, headers, provider)
        self.cache.put(provider, endpoint, cache_key, body)
        self.calls += 1
        return body

    def _fetch(
        self,
        url: str,
        method: str,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
        headers: dict[str, str] | None,
        provider: str,
    ) -> Any:
        import httpx  # imported lazily so replay-mode never loads a network stack

        merged = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        merged.update(headers or {})

        last: Exception | None = None
        for _attempt in range(self.max_retries):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    resp = client.request(method, url, params=params, json=json_body, headers=merged)
                if resp.status_code in (401, 403):
                    raise ProviderUnavailable(provider, f"auth failed ({resp.status_code}) for {url}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = ProviderError(provider, f"retryable {resp.status_code}")
                    continue
                if resp.status_code >= 400:
                    raise ProviderError(provider, f"http {resp.status_code}: {resp.text[:200]}")
                return resp.json()
            except ProviderUnavailable:
                raise
            except ProviderError as exc:
                last = exc
            except Exception as exc:  # noqa: BLE001 - network/parse errors are retryable
                last = ProviderError(provider, f"{type(exc).__name__}: {exc}")
        raise last or ProviderError(provider, "request failed")


class Provider:
    """Base for every adapter."""

    name: str = "unset"
    env_key: str | None = None
    cost_per_call_usd: float = 0.0

    #: Declared request/response contract for the adapter's load-bearing call.
    #: None means "not yet pinned down" — `doctor` reports that as such rather
    #: than implying the shape is known.
    CONTRACT: ProviderContract | None = None

    def __init__(self, settings: Settings, transport: HttpTransport) -> None:
        self.settings = settings
        self.transport = transport

    @property
    def available(self) -> bool:
        """Key present, or keyless. In replay mode everything is available."""
        if self.transport.mode is not CacheMode.LIVE:
            return True
        return self.settings.has_key(self.name)

    def _key(self) -> str:
        key = self.settings.api_key(self.name)
        if key is None and self.env_key is not None and self.transport.mode is CacheMode.LIVE:
            raise ProviderUnavailable(self.name, f"missing {self.env_key}")
        # Record/replay tests use synthetic/cache responses. Return a harmless
        # placeholder so auth header construction cannot force live credentials.
        return key or "CACHE_MODE_PLACEHOLDER"

    def _auth_headers(self) -> dict[str, str]:
        """Credential headers. Never enters the cache key or the stored body."""
        return {}

    def _require(self, condition: bool, message: str) -> None:
        if not condition:
            raise ProviderSchemaError(self.name, message)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<{type(self).__name__} name={self.name} available={self.available}>"


class TokenResolver(Provider):
    """symbol/text -> mint candidates, and mint -> metadata."""

    @abstractmethod
    def search(self, query: str) -> list[TokenCandidate]: ...

    @abstractmethod
    def token_info(self, mint: str) -> TokenInfo | None: ...


class PairSource(Provider):
    """mint -> every tradeable pair, including bonding curves."""

    @abstractmethod
    def pairs_for_mint(self, mint: str) -> list[PairInfo]: ...


class CandleSource(Provider):
    @abstractmethod
    def candles(
        self, mint: str, t_from: datetime, t_to: datetime, *, interval: str = "1m", pair: PairInfo | None = None
    ) -> list[Candle]: ...


class TradeSource(Provider):
    """The non-substitutable capability: trade-level buyers with OWNER addresses."""

    #: True when the provider returns the wallet owner directly. When False the
    #: pipeline must resolve token-account -> owner itself, which costs an extra
    #: call per unique account and is flagged in the run warnings.
    returns_owner: bool = False

    #: True when the provider indexes pump.fun bonding-curve trades. When False
    #: the earliest buyer cohort is invisible and lead times are biased late.
    covers_bonding_curve: bool = False

    @abstractmethod
    def trades(
        self,
        mint: str,
        t_from: datetime,
        t_to: datetime,
        *,
        side: Side | None = None,
        pair: PairInfo | None = None,
        limit: int = 1000,
    ) -> list[Swap]: ...


class WalletHistorySource(Provider):
    """The base-rate denominator. Without this, ranking is spray-and-pray."""

    @abstractmethod
    def wallet_stats(self, address: str, t_from: datetime, t_to: datetime) -> WalletHistoryStats | None: ...


class FundingSource(Provider):
    @abstractmethod
    def first_funder(self, address: str) -> FundingInfo | None: ...
