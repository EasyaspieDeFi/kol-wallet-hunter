"""Helius adapter — funding graph + last-resort trade source. UNVERIFIED live.

Probed 2026-08-26: https://mainnet.helius-rpc.com/ returns 401 Unauthorized
without `?api-key=`, confirming the host and the query-param auth scheme.

Only **read** RPC methods appear here. State-changing RPC methods are
deliberately absent, and tests/safety/test_no_trading.py asserts they stay absent.
"""

from __future__ import annotations

from datetime import datetime

from ..lib.timeutil import parse_ts
from ..models import FundingInfo, PairInfo, Side, Swap
from .base import FundingSource, TradeSource

RPC_BASE = "https://mainnet.helius-rpc.com/"
API_BASE = "https://api.helius.xyz/v0"

#: Read-only allowlist. Anything not in here cannot be called by this adapter.
ALLOWED_RPC_METHODS = frozenset({"getSignaturesForAddress", "getTransaction", "getAccountInfo", "getHealth"})


class HeliusProvider(FundingSource, TradeSource):
    name = "helius"
    env_key = "HELIUS_API_KEY"
    cost_per_call_usd = 0.0002

    returns_owner = False  # raw RPC yields token accounts; owner needs resolution
    covers_bonding_curve = True  # it is raw chain data, so nothing is missing — just costly

    def _rpc(self, method: str, params: list) -> dict:
        if method not in ALLOWED_RPC_METHODS:
            # Structural gate: a typo or a future edit cannot reach a write method.
            raise ValueError(f"RPC method {method!r} is not on the read-only allowlist")
        body = self.transport.request(
            self.name,
            f"rpc:{method}",
            url=f"{RPC_BASE}?api-key={self._key()}" if self.settings.api_key(self.name) else RPC_BASE,
            method="POST",
            json_body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers={"Content-Type": "application/json"},
        )
        self._require(isinstance(body, dict), f"{method}: expected object")
        if body.get("error"):
            self._require(False, f"{method}: rpc error {body['error']!r:.200}")
        return body.get("result") or {}

    def first_funder(self, address: str) -> FundingInfo | None:
        """Oldest inbound transfer = the account's origin. Drives cluster edge 1."""
        body = self.transport.request(
            self.name,
            "addresses/transactions",
            url=f"{API_BASE}/addresses/{address}/transactions",
            params={"type": "TRANSFER", "limit": 100},
            headers={},
        )
        rows = body if isinstance(body, list) else []
        oldest: dict | None = None
        for tx in rows:
            if not isinstance(tx, dict):
                continue
            for transfer in tx.get("nativeTransfers") or []:
                if transfer.get("toUserAccount") != address:
                    continue
                if oldest is None or (tx.get("timestamp") or 0) < (oldest.get("timestamp") or 0):
                    oldest = {"timestamp": tx.get("timestamp"), "from": transfer.get("fromUserAccount")}
        if not oldest:
            return FundingInfo(address=address)
        return FundingInfo(
            address=address,
            first_funder=oldest.get("from"),
            first_funded_ts=parse_ts(oldest["timestamp"]) if oldest.get("timestamp") else None,
        )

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
        """Parse SWAP events from enhanced transactions on the pool address.

        This is the fallback of last resort: it is the slowest and most expensive
        path per event, and it needs a pool address to anchor on.
        """
        if not pair or not pair.pair_address:
            return []
        body = self.transport.request(
            self.name,
            "addresses/swaps",
            url=f"{API_BASE}/addresses/{pair.pair_address}/transactions",
            params={"type": "SWAP", "limit": min(int(limit), 100)},
            headers={},
        )
        rows = body if isinstance(body, list) else []
        out: list[Swap] = []
        for i, tx in enumerate(rows):
            if not isinstance(tx, dict) or not tx.get("signature") or tx.get("timestamp") is None:
                continue
            ts = parse_ts(tx["timestamp"])
            if not (t_from <= ts <= t_to):
                continue
            swap_event = (tx.get("events") or {}).get("swap") or {}
            outputs = swap_event.get("tokenOutputs") or []
            inputs = swap_event.get("tokenInputs") or []
            got_mint = any((o or {}).get("mint") == mint for o in outputs)
            row_side = Side.BUY if got_mint else Side.SELL
            if side is not None and row_side is not side:
                continue
            leg = next((x for x in (outputs if got_mint else inputs) if (x or {}).get("mint") == mint), {})
            wallet = tx.get("feePayer") or leg.get("userAccount")
            if not wallet:
                continue
            out.append(
                Swap(
                    sig=tx["signature"],
                    ix_index=i,
                    pair_id=pair.pair_address,
                    mint=mint,
                    wallet=wallet,
                    signer=tx.get("feePayer"),
                    side=row_side,
                    base_amt=float((leg.get("rawTokenAmount") or {}).get("tokenAmount", 0) or 0),
                    quote_amt=float(swap_event.get("nativeInput", {}).get("amount", 0) or 0) / 1e9,
                    ts=ts,
                    slot=tx.get("slot"),
                    program=tx.get("source"),
                    flags=("owner_is_fee_payer",),
                )
            )
        return out
