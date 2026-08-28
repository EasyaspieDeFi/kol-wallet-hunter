"""DexScreener adapter — keyless. Response shape VERIFIED LIVE 2026-08-26.

Two things confirmed by probe that are easy to get wrong:
  * A custom User-Agent is mandatory. The default Python urllib UA gets a
    Cloudflare 403 (error 1010); `khunt`'s UA gets 200. Handled in HttpTransport.
  * `search` ranks impostors above the real token — a query for "WIF" returns two
    fake "dogwifhat" mints ahead of the canonical one. This is exactly why
    resolve.py scores candidates against mention time instead of taking rank 0.
"""

from __future__ import annotations

from datetime import datetime

from ..models import PairInfo, TokenCandidate, TokenInfo
from .base import PairSource, TokenResolver

BASE = "https://api.dexscreener.com"
BONDING_CURVE_DEXES = {"pumpfun", "pump", "moonshot"}


def _f(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _pair_to_candidate(raw: dict) -> TokenCandidate | None:
    base = raw.get("baseToken") or {}
    mint = base.get("address")
    if not mint:
        return None
    return TokenCandidate(
        mint=mint,
        symbol=base.get("symbol"),
        name=base.get("name"),
        pair_address=raw.get("pairAddress"),
        dex=raw.get("dexId"),
        quote_mint=(raw.get("quoteToken") or {}).get("address"),
        liquidity_usd=_f((raw.get("liquidity") or {}).get("usd")),
        volume_24h_usd=_f((raw.get("volume") or {}).get("h24")),
        pair_created_at=raw.get("pairCreatedAt"),  # epoch ms; parse_ts handles it
    )


class DexScreenerProvider(TokenResolver, PairSource):
    name = "dexscreener"
    env_key = None  # keyless
    cost_per_call_usd = 0.0

    def search(self, query: str) -> list[TokenCandidate]:
        body = self.transport.request(self.name, "search", url=f"{BASE}/latest/dex/search", params={"q": query})
        self._require(isinstance(body, dict), f"search: expected object, got {type(body).__name__}")
        pairs = body.get("pairs") or []
        self._require(isinstance(pairs, list), "search: 'pairs' must be a list")

        out: list[TokenCandidate] = []
        for raw in pairs:
            if not isinstance(raw, dict) or raw.get("chainId") != "solana":
                continue
            cand = _pair_to_candidate(raw)
            if cand:
                out.append(cand)
        return out

    def pairs_for_mint(self, mint: str) -> list[PairInfo]:
        body = self.transport.request(
            self.name, "token-pairs", url=f"{BASE}/token-pairs/v1/solana/{mint}", params={}
        )
        # This endpoint returns a bare list, unlike /latest/dex/* which wraps in {"pairs": ...}.
        raw_pairs = body if isinstance(body, list) else (body or {}).get("pairs") or []
        self._require(isinstance(raw_pairs, list), "token-pairs: expected a list")

        out: list[PairInfo] = []
        for raw in raw_pairs:
            if not isinstance(raw, dict):
                continue
            address = raw.get("pairAddress")
            if not address:
                continue
            dex = (raw.get("dexId") or "").lower()
            labels = {str(x).lower() for x in (raw.get("labels") or [])}
            out.append(
                PairInfo(
                    id=f"{self.name}:{address}",
                    mint=mint,
                    dex=raw.get("dexId"),
                    pair_address=address,
                    quote_mint=(raw.get("quoteToken") or {}).get("address"),
                    created_at=raw.get("pairCreatedAt"),
                    liquidity_usd=_f((raw.get("liquidity") or {}).get("usd")),
                    is_bonding_curve=dex in BONDING_CURVE_DEXES or "bondingcurve" in labels,
                )
            )
        return out

    def token_info(self, mint: str) -> TokenInfo | None:
        pairs = self.pairs_for_mint(mint)
        if not pairs:
            return None
        body = self.transport.request(
            self.name, "token-pairs", url=f"{BASE}/token-pairs/v1/solana/{mint}", params={}
        )
        raw_pairs = body if isinstance(body, list) else (body or {}).get("pairs") or []
        base = next((p.get("baseToken") for p in raw_pairs if isinstance(p, dict) and p.get("baseToken")), {})
        created: datetime | None = min((p.created_at for p in pairs if p.created_at), default=None)
        return TokenInfo(mint=mint, symbol=base.get("symbol"), name=base.get("name"), created_at=created)
