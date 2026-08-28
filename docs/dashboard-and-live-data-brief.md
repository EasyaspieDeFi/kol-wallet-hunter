# KOL Wallet Hunter Dashboard + Live Data Brief

_Last updated: 2026-08-26_

## Current state

The KOL Hunter dashboard is a **research-only inspection layer** for `khunt` run outputs. It is reachable on the tailnet at:

```txt
http://private-host.example.invalid:4200
```

It is also linked from the Home Dashboard as the **KOL Hunter** tile.

## What the dashboard does now

The dashboard reads local `khunt` report folders and renders them in a browser:

```txt
reports/<run_id>/
  run.json
  events.csv
  wallets.csv
  report.md
  evidence/<wallet>.md
```

It also reads the committed fixture/demo run from:

```txt
tests/fixtures/record-out/
```

### Tabs

- **Overview** — run metadata, counts, warnings, cache/network summary, and raw `report.md`.
- **Events** — KOL/pump event rows from `events.csv`.
- **Wallet rankings** — ranked wallets from `wallets.csv`, including score, class, denominator, lag survival, ROI/copy metrics when present.
- **Wallet evidence** — evidence markdown for a selected wallet.
- **Live readiness** — runs `uv run khunt --json doctor` and shows provider capability readiness and env var **presence only**.

## New interactive action

The dashboard now includes an **Actions** panel with:

- **Generate demo report** — runs the committed offline replay fixture and writes a new local report under `reports/`.
- **Refresh runs** — reloads the run list.

The demo action executes this fixed safe command:

```bash
uv run khunt --db tests/fixtures/fixtures.sqlite \
  --cache-mode replay \
  --json run \
  --events tests/fixtures/events_fixture.yaml \
  --out reports/
```

This uses replay fixtures only. It does **not** use live APIs, sign, trade, alert, or display secret values.

## Safety boundaries

This project remains research-only:

- No trading execution.
- No private keys.
- No signing.
- No auto-buy/copy-trade/follow execution logic.
- No outbound alerts from the dashboard.
- Provider checks display env var names and key presence only, never secret values.

## Current provider readiness

Latest `khunt doctor` state:

- **Allium**: key present; ready for wallet history and funding source.
- **Dexscreener**: keyless; ready for token/pair lookup.
- **Candle source**: not ready.
- **Trade source / early buyers**: not ready.
- **Full live GO**: false.

Missing env vars blocking full live mode:

```txt
BIRDEYE_API_KEY
BITQUERY_API_KEY
HELIUS_API_KEY
SOLANATRACKER_API_KEY
```

KOL/social ingestion needs no key: X access is OAuth against a premium account, and mention *timestamps* decode straight from the status id (`lib.timeutil.tweet_id_to_ts`).

## Provider fit summary

### Bitquery

**Fit:** strongest single provider candidate for early-buyer trade data.

- Early-buyer trade data: excellent fit via Solana DEX trade tables such as `DEXTradeByTokens`.
- Useful fields: owner wallet, signature, timestamp, side, price, amount, pool, program.
- Coverage: Pump.fun and major Solana DEXes, depending plan/query coverage.
- Candles/OHLCV: can be derived from the same trade table by time buckets.
- Public pricing seen in research: Personal around `$39/mo`, Pro around `$79/mo`, Scale around `$239/mo`, Solana archive trading pack around `$210/mo`, and MCP/trading-specific pricing around `$15–$19/mo` depending source timing.

**Why it matters:** this is likely the fastest path to real early-buyer rows and backtests.

### Solana Tracker

**Fit:** practical cheaper/easier fallback for token trades and OHLCV.

- Early-buyer trade data: likely available via token time-range transactions/trades endpoints.
- Candles/OHLCV: available.
- Public pricing seen in research: Advanced around `€50/mo`, Pro around `€200/mo`, Premium around `€397/mo`.

**Why it matters:** potentially simpler REST integration than Bitquery, if its token trade endpoint gives enough wallet/time detail.

### Birdeye

**Fit:** strong market-data/OHLCV provider; possible token transaction source.

- Candles/OHLCV: yes.
- Token transaction history: yes, depending endpoint/plan.
- Public pricing seen in research: Lite around `$39/mo`, Starter around `$99/mo`, Premium around `$199/mo`.

**Why it matters:** a good candle/price source even if another provider supplies early-buyer trades.

### Helius

**Fit:** fallback raw/enhanced transaction parser.

- Good Solana infra provider.
- Can help inspect raw/enhanced transactions.
- More engineering needed to reconstruct DEX trade rows/pool activity cleanly.
- Public tiers seen in research: free through higher paid tiers up to around `$999/mo`.

**Why it matters:** useful fallback, but not the easiest first path for a KOL wallet hunter.

### Allium

**Fit:** already wired for wallet history/funding source; may or may not support the exact token/time DEX trade queries needed on current plan.

- Existing key is present and working for `khunt` readiness.
- Current implemented capabilities: wallet history and funding source.
- Not currently implemented as a candle source or trade source in `khunt`.
- Pricing not clearly public; likely plan/contact/demo dependent.

**Why it matters:** try this first because the key is already available, but do not assume it can provide every required DEX trade/candle query until contract-tested.

## Recommended build sequence

1. **Use the dashboard Actions panel** to generate and inspect demo reports.
2. **Validate the UX**: Overview → Events → Wallet rankings → Wallet evidence → Live readiness.
3. **Try Allium first** for real wallet history/funding-source enrichment because the key is already wired.
4. **Add one real early-buyer trade provider**:
   - Prefer Bitquery if the goal is high-confidence historical DEX trade rows.
   - Use Solana Tracker if cost/simplicity matters more and the endpoint includes wallet/time detail.
5. **Add a candle source**:
   - Birdeye or Bitquery are the likely candidates.
6. **Run 20–100 real KOL/pump events** before considering heavy data or warehouse ingestion.
7. Only after the signal survives real-event validation, consider larger-scale storage/warehouse options.

## Why not download the huge dataset yet?

The local machine does not have enough free space for the previously discussed heavy dataset path. The planner estimated roughly `~475 GB` needed, while `/home/example-user/dev` had only about `28 GB` free at the time of the check.

More importantly, the system should prove signal quality on 20–100 real events before spending storage/network/provider budget on warehouse-scale ingestion.

## Commands

### Start dashboard for iOS/Tailscale

```bash
cd /home/example-user/dev/kol-wallet-hunter/web
npm run dev:tailnet
```

Open:

```txt
http://private-host.example.invalid:4200
```

### Generate a demo report manually

```bash
cd /home/example-user/dev/kol-wallet-hunter
uv run khunt --db tests/fixtures/fixtures.sqlite \
  --cache-mode replay \
  --json run \
  --events tests/fixtures/events_fixture.yaml \
  --out reports/
```

### Check provider readiness manually

```bash
cd /home/example-user/dev/kol-wallet-hunter
uv run khunt --json doctor
```

## Practical interpretation

Right now the dashboard proves the workflow and lets you inspect evidence, but it is not yet a live hunter. The next real unlock is **trade/candle provider coverage**, not UI polish.

Once a provider supplies token-time-window trades and OHLCV, `khunt` can generate real run folders. The dashboard will then become useful as the evidence browser for those real runs.
