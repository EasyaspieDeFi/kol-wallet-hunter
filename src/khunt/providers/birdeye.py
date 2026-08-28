"""Birdeye adapter — OHLCV. UNVERIFIED against a live key (401 at probe time).

Endpoint reachability confirmed 2026-08-26: https://public-api.birdeye.so/defi/ohlcv
returns 401 {"success":false,"message":"Unauthorized"} without a key, which
confirms the host/path and the `X-API-KEY` auth scheme but nothing about the
response body. The parsing below follows the documented envelope
({"success":bool,"data":{"items":[...]}}) and will fail loudly via
ProviderSchemaError if that has drifted — which is the intended behaviour.
"""

from __future__ import annotations

from datetime import datetime

from ..models import Candle, PairInfo, TokenCandidate, TokenInfo
from .base import CandleSource, TokenResolver

BASE = "https://public-api.birdeye.so"
INTERVAL_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "1d": "1D"}


class BirdeyeProvider(CandleSource, TokenResolver):
    name = "birdeye"
    env_key = "BIRDEYE_API_KEY"
    cost_per_call_usd = 0.0005  # order-of-magnitude placeholder; see docs/provider-matrix.md

    def _auth_headers(self) -> dict[str, str]:
        return {"X-API-KEY": self._key(), "x-chain": "solana"}

    def candles(
        self,
        mint: str,
        t_from: datetime,
        t_to: datetime,
        *,
        interval: str = "1m",
        pair: PairInfo | None = None,
    ) -> list[Candle]:
        params = {
            "address": mint,
            "type": INTERVAL_MAP.get(interval, "1m"),
            "time_from": int(t_from.timestamp()),
            "time_to": int(t_to.timestamp()),
        }
        body = self.transport.request(
            self.name, "defi/ohlcv", url=f"{BASE}/defi/ohlcv", params=params, headers=self._auth_headers()
        )
        self._require(isinstance(body, dict), f"ohlcv: expected object, got {type(body).__name__}")
        if body.get("success") is False:
            self._require(False, f"ohlcv: success=false ({body.get('message')})")
        items = ((body.get("data") or {}).get("items")) or []
        self._require(isinstance(items, list), "ohlcv: data.items must be a list")

        out: list[Candle] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            ts = it.get("unixTime") or it.get("time") or it.get("t")
            if ts is None:
                continue
            out.append(
                Candle(
                    ts=ts,
                    o=float(it.get("o", 0) or 0),
                    h=float(it.get("h", 0) or 0),
                    l=float(it.get("l", 0) or 0),
                    c=float(it.get("c", 0) or 0),
                    v_usd=float(it.get("vUsd", it.get("v", 0)) or 0),
                    trades=int(it.get("nTrades", 0) or 0),
                )
            )
        return sorted(out, key=lambda c: c.ts)

    def search(self, query: str) -> list[TokenCandidate]:
        body = self.transport.request(
            self.name,
            "defi/v3/search",
            url=f"{BASE}/defi/v3/search",
            params={"chain": "solana", "keyword": query, "target": "token"},
            headers=self._auth_headers(),
        )
        self._require(isinstance(body, dict), "search: expected object")
        out: list[TokenCandidate] = []
        for group in (body.get("data") or {}).get("items", []) or []:
            for raw in (group or {}).get("result", []) or []:
                if not isinstance(raw, dict) or not raw.get("address"):
                    continue
                out.append(
                    TokenCandidate(
                        mint=raw["address"],
                        symbol=raw.get("symbol"),
                        name=raw.get("name"),
                        liquidity_usd=float(raw.get("liquidity", 0) or 0),
                        volume_24h_usd=float(raw.get("volume_24h_usd", 0) or 0),
                    )
                )
        return out

    def token_info(self, mint: str) -> TokenInfo | None:
        body = self.transport.request(
            self.name,
            "defi/token_overview",
            url=f"{BASE}/defi/token_overview",
            params={"address": mint},
            headers=self._auth_headers(),
        )
        data = (body or {}).get("data") if isinstance(body, dict) else None
        if not data:
            return None
        return TokenInfo(
            mint=mint, symbol=data.get("symbol"), name=data.get("name"), decimals=data.get("decimals")
        )
