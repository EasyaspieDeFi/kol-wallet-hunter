# Early-buyer provider contract

The live MVP is blocked until at least one provider can answer the load-bearing question:

> For token mint `M`, between `start_ts` and `end_ts`, which owner wallets bought it, in which transactions, at what time/slot, for how much USD?

This is the contract every early-buyer source must satisfy before live scoring is trusted.

## Required request inputs

- `mint`: Solana token mint address.
- `start_ts`: UTC timestamp, inclusive.
- `end_ts`: UTC timestamp, exclusive or provider-documented inclusive; the adapter must normalize behavior.
- pagination cursor or offset if the provider limits rows.
- optional max rows / page size, bounded by config.

## Required normalized output fields

Each normalized swap row must include:

- `wallet`: owner wallet address, not pool/router/program address.
- `mint`: token mint being bought.
- `ts`: UTC timestamp.
- `slot`: Solana slot when available.
- `signature`: transaction signature.
- `side`: buy/sell from the wallet's perspective.
- `token_amount`: amount of the target token.
- `usd_amount`: notional USD amount, if provider supplies it or it can be derived safely.
- `price_usd`: execution price if available.
- `source`: provider name.

Rows that identify only pools, token accounts, routers, or programs are not enough for ranking; the pipeline needs owner wallets.

## Current provider candidates

### Bitquery `DEXTradeByTokens`

Primary candidate because it can expose Solana DEX trades by token and time window. The adapter must prove the documented envelope still returns owner wallet, signature, side, USD amount, timestamp, and slot.

### Solana Tracker

Fallback candidate if its plan/API returns owner wallet rows for token trades over a time window.

### Allium

Highest-leverage if the account exposes Solana DEX trade tables. It could replace several providers with SQL-like history and base-rate queries.

### Helius

Useful for funding graph and some transaction history. It is not automatically sufficient for early-buyer extraction unless the adapter can resolve owner wallet and swap semantics without write-side RPC.

## Live GO evidence

Before calling live mode “working,” capture one tiny real event with:

- at least one buyer owner wallet address,
- one transaction signature,
- measured page limit / archive depth,
- measured API cost or quota impact,
- replay cache entry that can be rerun offline,
- no secret values in logs or reports.

`khunt doctor` reports key presence and capability readiness, but **key present does not mean contract verified**. The `contract_verified_live` field stays false until a real row has been verified.
