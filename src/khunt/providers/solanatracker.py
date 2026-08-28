"""Solana Tracker adapter — fallback trade source. UNVERIFIED against a live key.

Probed 2026-08-26: https://data.solanatracker.io/trades/{mint} returns
401 {"error":"API key is required"}, confirming host/path shape and that auth is
required. Header name (`x-api-key`) and the response envelope below come from
their public docs, not from an observed 200.
"""

from __future__ import annotations

from datetime import datetime

from ..models import PairInfo, Side, Swap
from .base import TradeSource

BASE = "https://data.solanatracker.io"


def _f(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


class SolanaTrackerProvider(TradeSource):
    name = "solanatracker"
    env_key = "SOLANATRACKER_API_KEY"
    cost_per_call_usd = 0.002

    returns_owner = True
    covers_bonding_curve = True  # they index pump.fun; unconfirmed without a key

    def _auth_headers(self) -> dict[str, str]:
        return {"x-api-key": self._key()}

    def trades(
        self,
        mint: str,
        t_from: datetime,
        t_to: datetime,
        *,
        side: Side | None = None,
        pair: PairInfo | None = None,
        limit: int = 1000,
    ) -> list[Swap]:
        path = f"trades/{mint}" if not pair or not pair.pair_address else f"trades/{mint}/{pair.pair_address}"
        params = {
            "sortDirection": "asc",
            "from": int(t_from.timestamp() * 1000),
            "to": int(t_to.timestamp() * 1000),
            "limit": int(limit),
        }
        body = self.transport.request(
            self.name, path, url=f"{BASE}/{path}", params=params, headers=self._auth_headers()
        )
        self._require(isinstance(body, dict), f"{path}: expected object")
        rows = body.get("trades")
        self._require(isinstance(rows, list), f"{path}: 'trades' must be a list")

        out: list[Swap] = []
        for i, row in enumerate(rows or []):
            if not isinstance(row, dict):
                continue
            wallet = row.get("wallet") or row.get("owner")
            sig = row.get("tx") or row.get("signature")
            if not wallet or not sig:
                continue
            row_side = Side.SELL if str(row.get("type", "buy")).lower() == "sell" else Side.BUY
            if side is not None and row_side is not side:
                continue
            ts = row.get("time") or row.get("blockTime")
            if ts is None:
                continue
            out.append(
                Swap(
                    sig=sig,
                    ix_index=i,
                    pair_id=row.get("pool") or (pair.pair_address if pair else None),
                    mint=mint,
                    wallet=wallet,
                    signer=wallet,
                    side=row_side,
                    base_amt=_f((row.get("to") or {}).get("amount") or row.get("amount")),
                    quote_amt=_f(row.get("volume") or row.get("volumeUsd")),
                    price_usd=_f(row.get("priceUsd") or row.get("price")),
                    ts=ts,
                    slot=int(row["slot"]) if row.get("slot") is not None else None,
                    program=row.get("program"),
                    via_aggregator=row.get("aggregator"),
                )
            )
        return out
