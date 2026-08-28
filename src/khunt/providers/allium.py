"""Allium adapter — wallet history (base-rate denominator) + funding.

The ALLIUM_API_KEY lives OUTSIDE this repo, at
`/home/example-user/dev/.secrets/providers.env`, picked up by the parent-dir `*.env`
glob in `config.load_secrets`. (Renamed from `allium.env` 2026-08-27; that file
now holds every provider key, so the name is deliberately generic.) Probed 2026-08-26:
https://api.allium.so/api/v1/developer/ returns 403 {"detail":"Not authenticated"},
confirming the host/prefix from `freqtrade-allium/`'s convention.

Open question, unresolved without a live call (docs/provider-matrix.md, Q8):
whether this plan exposes Solana **DEX trade** tables by token. If it does, it
collapses the trade-source dependency into an already-paid provider and removes
Bitquery/Birdeye/Helius from the critical path. The MCP surface available in this
environment is wallet-centric only (`wallet_transactions`, `wallet_pnl`,
`price_history`, `token_search`) — good for enrichment, useless for discovery —
so the adapter is scoped to enrichment until that question is answered.
"""

from __future__ import annotations

from datetime import datetime

from ..lib.timeutil import iso, parse_ts
from ..models import FundingInfo, ProviderContract, WalletHistoryStats
from .base import FundingSource, WalletHistorySource

BASE = "https://api.allium.so/api/v1/developer"

#: Allium is scoped to enrichment, deliberately. It is *not* declared as a
#: trade_source: this endpoint is wallet-centric (give me an address, get its
#: transactions), and early-buyer discovery needs the inverse (give me a mint
#: and a time range, get every buyer). Until a Solana DEX-trades-by-token table
#: is confirmed on this plan, Allium cannot replace Bitquery on the critical
#: path — see docs/early-buyer-contract.md §"Why not Allium".
WALLET_HISTORY_CONTRACT = ProviderContract(
    provider="allium",
    capability="wallet_history",
    endpoint="wallet/transactions",
    required_env="ALLIUM_API_KEY",
    request_fields=("chain", "start_time", "end_time", "limit"),
    response_fields=(
        "items[].block_timestamp",
        "items[].activity_type",
        "items[].token_out_address",
    ),
    returns_owner=False,
    covers_bonding_curve=False,
    verified_live=False,
    verified_note=(
        "Host and X-API-Key scheme inferred from a 403 'Not authenticated' probe "
        "on 2026-08-26. The items/data/transactions envelope is accepted in all "
        "three spellings because which one this plan returns is unmeasured."
    ),
)


class AlliumProvider(WalletHistorySource, FundingSource):
    name = "allium"
    env_key = "ALLIUM_API_KEY"
    cost_per_call_usd = 0.0
    CONTRACT = WALLET_HISTORY_CONTRACT

    def _auth_headers(self) -> dict[str, str]:
        return {"X-API-Key": self._key()}

    def wallet_stats(self, address: str, t_from: datetime, t_to: datetime) -> WalletHistoryStats | None:
        """Distinct tokens bought in the window — the base-rate denominator.

        A wallet with a NULL denominator is excluded from ranking rather than
        scored optimistically. Getting this number is the difference between an
        alpha detector and a "buys everything" detector.
        """
        body = self.transport.request(
            self.name,
            "wallet/transactions",
            url=f"{BASE}/wallets/{address}/transactions",
            params={"chain": "solana", "start_time": iso(t_from), "end_time": iso(t_to), "limit": 1000},
            headers=self._auth_headers(),
        )
        self._require(isinstance(body, dict), "wallet/transactions: expected object")
        rows = body.get("items") or body.get("data") or body.get("transactions")
        self._require(isinstance(rows, list), "wallet/transactions: missing items/data/transactions list")

        mints: set[str] = set()
        buys = 0
        first_seen: datetime | None = None
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            ts_raw = row.get("block_timestamp") or row.get("timestamp") or row.get("time")
            if ts_raw is not None:
                ts = parse_ts(ts_raw)
                first_seen = ts if first_seen is None or ts < first_seen else first_seen
            activity = str(row.get("activity_type") or row.get("type") or "").lower()
            if "swap" not in activity and "buy" not in activity and "trade" not in activity:
                continue
            mint = row.get("token_out_address") or row.get("to_token") or row.get("mint")
            if mint:
                mints.add(str(mint))
                buys += 1

        window_days = max((t_to - t_from).total_seconds() / 86400.0, 1e-9)
        return WalletHistoryStats(
            address=address,
            distinct_tokens_bought=len(mints),
            total_buys=buys,
            first_seen_ts=first_seen,
            window_days=window_days,
        )

    def first_funder(self, address: str) -> FundingInfo | None:
        body = self.transport.request(
            self.name,
            "wallet/transfers",
            url=f"{BASE}/wallets/{address}/transactions",
            params={"chain": "solana", "limit": 1000, "activity_type": "transfer"},
            headers=self._auth_headers(),
        )
        rows = (body or {}).get("items") or (body or {}).get("data") or []
        oldest: tuple[datetime, str] | None = None
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or row.get("to_address") != address:
                continue
            ts_raw = row.get("block_timestamp") or row.get("timestamp")
            sender = row.get("from_address")
            if not ts_raw or not sender:
                continue
            ts = parse_ts(ts_raw)
            if oldest is None or ts < oldest[0]:
                oldest = (ts, str(sender))
        if oldest is None:
            return FundingInfo(address=address)
        return FundingInfo(address=address, first_funder=oldest[1], first_funded_ts=oldest[0])
