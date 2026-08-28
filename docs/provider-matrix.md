# Provider Matrix — Phase 0 Spike

Status: local implementation complete; live API verification is limited by missing provider credentials. No secrets were read or printed.

| Capability | Primary | Live status | MVP status | Notes |
|---|---|---:|---:|---|
| Token/pair lookup | DexScreener | Keyless; local probe artifacts exist in `.probe/` | GO | Used for symbol/search and token-pairs. Replay fixtures cover parser. |
| 1m OHLCV | Birdeye | Requires `BIRDEYE_API_KEY`; not live-verified here | Replay/mock GO; live blocked | Adapter follows documented `success/data/items` envelope and validates with pydantic. |
| Early buyers by mint/time | Bitquery `DEXTradeByTokens` | Requires `BITQUERY_API_KEY`; not live-verified here | Replay/mock GO; live blocked | This is the load-bearing source: must return owner wallet, tx signature, side, USD, timestamp, slot. |
| Early buyers fallback | Solana Tracker | Requires API access; not live-verified here | Adapter surface only | Candidate fallback if Bitquery unavailable. |
| Wallet history/base rate | Allium | `ALLIUM_API_KEY` present in `/home/example-user/dev/.secrets/providers.env`; not live-verified | Replay/mock GO | If Allium has Solana DEX trade tables, it could replace multiple providers. Highest-leverage follow-up. |
| Funding graph | Helius | Requires `HELIUS_API_KEY`; not live-verified here | Adapter surface + replay | Read-only endpoints only. No signing/state-changing RPC calls. |

## Go / no-go

- **Offline MVP:** GO. Fixture/replay mode exercises the full pipeline with zero API keys and fails loudly on cache misses.
- **Live MVP:** NO-GO until at least one early-buyer trade source is provisioned (Bitquery, Solana Tracker, or verified Allium DEX coverage).
- **Trading/execution:** intentionally impossible by project scope: no signing deps, no execution CLI verbs, and safety tests enforce this.

## Next live spike

With read-only keys available, run one tiny event through:

1. DexScreener token-pairs lookup.
2. Birdeye 1m OHLCV for anchor ± window.
3. Bitquery/Solana Tracker/Allium early buys for mint and time range.
4. One wallet history/base-rate lookup.

The required evidence for live GO is: one real buyer owner address, one real transaction signature, archive depth, page limit, and measured cost per event.
