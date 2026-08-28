# kol-wallet-hunter (`khunt`)

Research-only analysis of which Solana wallets bought before KOL-driven pumps.

**Read-only by construction.** No signing library is in the dependency tree, no
private key is readable by the config loader, no CLI verb resembles execution,
and `tests/safety/test_no_trading.py` asserts all three against the resolved
environment. This is a separate package from `trading-agent/` precisely so those
properties are enforced by the filesystem and the dependency resolver rather than
by discipline.

## Quick start (offline, zero API keys)

```bash
cd kol-wallet-hunter
uv venv --python 3.11 && uv pip install -e ".[dev]"
uv run pytest -q          # full suite, offline; replay mode raises on any network attempt
uv run ruff check .
uv run khunt doctor       # provider reachability + key PRESENCE (never values)
```

Run the pipeline on the committed fixtures:

```bash
uv run khunt --db tests/fixtures/fixtures.sqlite --cache-mode replay run --events tests/fixtures/events_fixture.yaml --out reports/
```

## Status

Phases 0–5 are implemented. **Phase 4 (KOL feed) and Phase 5 (watch) are
research-only stubs**: they read, they write evidence to stdout/file, and they
contain no outbound delivery code path at all.

The blocker is credentials, not code — see `docs/provider-matrix.md`. Only
DexScreener (keyless) is live-usable today; the trade source that supplies early
buyers has no key, so live discovery is **NO-GO** until one is provisioned. Every
adapter is written against its documented envelope and validated by pydantic at
the boundary, so a drifted field fails loudly instead of scoring quietly wrong.

## Commands

```
khunt doctor                                    provider + key presence
khunt resolve --symbol '$MOON' --at <ts> --json ticker/URL/text -> mint + confidence
khunt events import events.yaml                 validate + upsert
khunt events list [--status ...]
khunt candles  --event evt_001
khunt detect   --event evt_001 [--explain]
khunt buyers   --event evt_001 [--lookback 24h] [--limit 20]
khunt enrich   --event evt_001
khunt score    --events all
khunt classify --wallet <addr> [--why]
khunt simulate --wallet <addr> --lag 45s --size-usd 500 [--sweep-lag]
khunt report   --run <id> --out reports/
khunt run      --events events.yaml --out reports/ --cache-mode replay
khunt cache    stats | prune | export-fixture
khunt kol sync --source <x-research.json>       Phase 4; holds ambiguous for confirm
khunt watch    --mints <m1,m2> --out evidence.jsonl   Phase 5; stdout/file only
```

Global: `--db` `--config` `--cache-mode {live,record,replay}` `--json` `--verbose`
`--max-cost-usd`.

There is deliberately no `buy`, `sell`, `trade`, `execute`, `follow`, or
`auto-buy`, and no `--send` anywhere.

## How to read the output

`reports/<run_id>/` contains `report.md`, `wallets.csv`, `events.csv`,
`run.json`, and `evidence/<wallet>.md`.

Three things matter more than the score:

- **`base_rate_denom`** — how many distinct tokens the wallet bought in the
  window. A wallet that buys everything looks early on every pump by
  construction. A wallet with no denominator is *excluded from ranking*, never
  scored optimistically.
- **`lag_survival`** — the fraction of the wallet's edge that survives the ~45s
  you need to see and mirror a trade. Below 0.30 it is flagged `not_copyable`
  regardless of score. High score + low survival means they were right and you
  still would not have made money.
- **`wallet_class`** — `likely_insider` wallets score highest and are the *worst*
  copy targets: their edge is access you cannot reproduce, and the follower flow
  they exit into would be yours. The report flags them as non-targets.

Below ~20–30 confirmed events these scores are noise dressed as signal; the
report prints that warning itself when the corpus is too thin.

## Layout

```
src/khunt/
  cli.py config.py db.py cache.py models.py errors.py
  providers/   base.py (ABCs + the only network path) + one file per adapter
  pipeline/    resolve candles detect buyers exits enrich classify score simulate report run
               kolfeed (Phase 4) watch (Phase 5)
  lib/         timeutil solana stats graph
config/        default.yaml (every tunable) known_addresses.yaml kols.yaml
tests/         unit/ integration/ safety/ fixtures/
```

`config/default.yaml` holds every threshold and weight. Nothing is hardcoded.

## Local dashboard

`web/` is a local-only, research-only web dashboard for browsing run output
(overview, events, wallet rankings, wallet evidence), generating a safe replay
fixture report, and checking provider/live-readiness. Read-only viewing needs no
keys; the demo action writes only `reports/<run_id>/` from committed fixtures.
See [`web/README.md`](web/README.md); quick start:

```bash
cd web && npm install && npm run dev
```

For the provider/dashboard handoff brief, see
[`docs/dashboard-and-live-data-brief.md`](docs/dashboard-and-live-data-brief.md).

## Testing model

`api_cache` is the linchpin: record once with keys, replay forever without them.
In replay mode a cache miss raises `ReplayCacheMiss` and **never** falls through
to the network — a suite that quietly reaches the internet is a suite that passes
for the wrong reason.

Fixtures are built by driving the real adapters through a synthetic responder, so
cache keys are produced by the production code path. Changing an adapter's
request shape re-keys its fixtures automatically instead of causing a mystery
replay miss.
