"""Bitquery adapter — the primary trade source. UNVERIFIED against a live key.

Probed 2026-08-26: both https://streaming.bitquery.io/eap and
https://graphql.bitquery.io return 401 with a pointer to their authorization
docs, confirming host + auth scheme (Bearer) and nothing more. The published
docs page is JS-rendered and returned no extractable text to the fetcher, so the
query below is written from the documented `DEXTradeByTokens` shape and is
**explicitly unconfirmed**.

The field that matters most is the buyer address. Bitquery exposes both
`Trade.Account.Address` (the token account) and `Trade.Account.Owner`
(the wallet). We read Owner and fall back to Address only with a flag, because
keying a wallet on its token account silently splits one trader into many.
"""

from __future__ import annotations

from datetime import datetime

from ..lib.timeutil import iso
from ..models import Candle, PairInfo, ProviderContract, Side, Swap
from .base import CandleSource, TradeSource

EAP_ENDPOINT = "https://streaming.bitquery.io/eap"

#: The early-buyer contract, in one place. Prose lives in
#: `docs/early-buyer-contract.md`; this is the machine-checkable half.
#:
#: `response_fields` are dotted paths into a single `DEXTradeByTokens` row.
#: `tests/unit/test_provider_contract.py` asserts each of them is actually
#: requested by TRADES_QUERY, so the doc and the wire format cannot diverge
#: without a test failing.
EARLY_BUYER_CONTRACT = ProviderContract(
    provider="bitquery",
    capability="trade_source",
    endpoint="DEXTradeByTokens.trades",
    required_env="BITQUERY_API_KEY",
    request_fields=("mint", "from", "to", "limit"),
    response_fields=(
        "Block.Time",
        "Block.Slot",
        "Transaction.Signature",
        "Transaction.Signer",
        "Trade.Side.Type",
        "Trade.Amount",
        "Trade.AmountInUSD",
        "Trade.PriceInUSD",
        "Trade.Account.Owner",
        "Trade.Account.Address",
        "Trade.Market.MarketAddress",
        "Trade.Dex.ProtocolName",
    ),
    returns_owner=True,
    covers_bonding_curve=True,
    verified_live=False,
    verified_note=(
        "Host and Bearer auth confirmed by a 401 probe on 2026-08-26. The query "
        "shape is written from the documented DEXTradeByTokens surface and has "
        "never been executed against a real key. `covers_bonding_curve` is a "
        "claim from the docs, not a measurement."
    ),
)

TRADES_QUERY = """
query EarlyBuyers($mint: String!, $from: DateTime!, $to: DateTime!, $limit: Int!) {
  Solana(dataset: archive) {
    DEXTradeByTokens(
      limit: {count: $limit}
      orderBy: {ascending: Block_Time}
      where: {
        Trade: {Currency: {MintAddress: {is: $mint}}}
        Block: {Time: {since: $from, till: $to}}
        Transaction: {Result: {Success: true}}
      }
    ) {
      Block { Time Slot }
      Transaction { Signature Signer }
      Trade {
        Side { Type }
        Amount
        AmountInUSD
        PriceInUSD
        Dex { ProtocolName ProgramAddress }
        Account { Address Owner }
        Market { MarketAddress }
      }
    }
  }
}
"""

OHLCV_QUERY = """
query Candles($mint: String!, $from: DateTime!, $to: DateTime!) {
  Solana(dataset: archive) {
    DEXTradeByTokens(
      orderBy: {ascendingByField: "Block_Timefield"}
      where: {
        Trade: {Currency: {MintAddress: {is: $mint}}}
        Block: {Time: {since: $from, till: $to}}
      }
    ) {
      Block { Timefield: Time(interval: {in: minutes, count: 1}) }
      volumeUsd: sum(of: Trade_AmountInUSD)
      count
      Trade {
        open: PriceInUSD(minimum: Block_Time)
        high: PriceInUSD(maximum: Trade_PriceInUSD)
        low: PriceInUSD(minimum: Trade_PriceInUSD)
        close: PriceInUSD(maximum: Block_Time)
      }
    }
  }
}
"""


def _f(value: object, default: float = 0.0) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


class BitqueryProvider(TradeSource, CandleSource):
    name = "bitquery"
    env_key = "BITQUERY_API_KEY"
    cost_per_call_usd = 0.01  # placeholder until a real key lets us measure

    # Owner is available in the response shape; bonding-curve coverage is one of
    # the open questions that only a live key can settle (docs/provider-matrix.md).
    returns_owner = True
    covers_bonding_curve = True
    CONTRACT = EARLY_BUYER_CONTRACT

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key()}", "Content-Type": "application/json"}

    def _gql(self, endpoint: str, query: str, variables: dict) -> dict:
        body = self.transport.request(
            self.name,
            endpoint,
            url=EAP_ENDPOINT,
            method="POST",
            json_body={"query": query, "variables": variables},
            headers=self._auth_headers(),
        )
        self._require(isinstance(body, dict), f"{endpoint}: expected object")
        if body.get("errors"):
            self._require(False, f"{endpoint}: graphql errors {body['errors']!r:.200}")
        data = ((body.get("data") or {}).get("Solana")) or {}
        self._require(isinstance(data, dict), f"{endpoint}: missing data.Solana")
        return data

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
        data = self._gql(
            "DEXTradeByTokens.trades",
            TRADES_QUERY,
            {"mint": mint, "from": iso(t_from), "to": iso(t_to), "limit": int(limit)},
        )
        rows = data.get("DEXTradeByTokens") or []
        self._require(isinstance(rows, list), "trades: DEXTradeByTokens must be a list")

        out: list[Swap] = []
        # A renamed field must not look like "this token had no buyers". Rows
        # dropped because they lack an owner or a signature are counted, and if
        # *every* row dies that way the adapter fails loudly instead of
        # returning [] into a pipeline that will happily score nothing.
        structural_drops = 0
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                structural_drops += 1
                continue
            trade = row.get("Trade") or {}
            block = row.get("Block") or {}
            txn = row.get("Transaction") or {}
            account = trade.get("Account") or {}

            side_type = ((trade.get("Side") or {}).get("Type") or "").lower()
            row_side = Side.SELL if side_type in ("sell", "ask") else Side.BUY
            if side is not None and row_side is not side:
                continue

            flags: list[str] = []
            owner = account.get("Owner")
            if not owner:
                # Falling back to the token account means the "wallet" is really an
                # ATA. Flagged, never silently accepted.
                owner = account.get("Address")
                flags.append("owner_unresolved")
            if not owner or not txn.get("Signature"):
                structural_drops += 1
                continue
            signer = txn.get("Signer")
            if signer and signer != owner:
                flags.append("signer_owner_mismatch")

            out.append(
                Swap(
                    sig=txn["Signature"],
                    ix_index=i,
                    pair_id=(trade.get("Market") or {}).get("MarketAddress"),
                    mint=mint,
                    wallet=owner,
                    signer=signer,
                    side=row_side,
                    base_amt=_f(trade.get("Amount")),
                    quote_amt=_f(trade.get("AmountInUSD")),
                    price_usd=_f(trade.get("PriceInUSD")),
                    ts=block.get("Time"),
                    slot=int(block["Slot"]) if block.get("Slot") is not None else None,
                    program=(trade.get("Dex") or {}).get("ProtocolName"),
                    flags=tuple(flags),
                )
            )

        self._require(
            not (rows and not out and structural_drops),
            f"trades: all {structural_drops}/{len(rows)} rows lacked "
            "Trade.Account.Owner/Address or Transaction.Signature — the response "
            "shape has drifted from docs/early-buyer-contract.md",
        )
        return out

    def candles(
        self,
        mint: str,
        t_from: datetime,
        t_to: datetime,
        *,
        interval: str = "1m",
        pair: PairInfo | None = None,
    ) -> list[Candle]:
        data = self._gql("DEXTradeByTokens.ohlcv", OHLCV_QUERY, {"mint": mint, "from": iso(t_from), "to": iso(t_to)})
        rows = data.get("DEXTradeByTokens") or []
        out: list[Candle] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            trade = row.get("Trade") or {}
            ts = (row.get("Block") or {}).get("Timefield")
            if ts is None:
                continue
            out.append(
                Candle(
                    ts=ts,
                    o=_f(trade.get("open")),
                    h=_f(trade.get("high")),
                    l=_f(trade.get("low")),
                    c=_f(trade.get("close")),
                    v_usd=_f(row.get("volumeUsd")),
                    trades=int(row.get("count", 0) or 0),
                )
            )
        return sorted(out, key=lambda c: c.ts)
