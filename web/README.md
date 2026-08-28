# khunt dashboard (local, research-only)

A local-only web dashboard for inspecting `khunt` run output, generating a
safe replay-fixture report, and checking provider/live-readiness. It never
signs, buys, sells, copy-trades, auto-executes, or sends any outbound alert.
See the safety banner in the app itself and the root [README.md](../README.md).

## Run it

From the project root:

```bash
cd web
npm install
npm run dev
```

Then open the URL Vite prints (default `http://127.0.0.1:5173`). The dev
server binds to localhost only.

### Tailscale / iOS access

To make the dashboard reachable from the operator's iPad/phone over Tailscale, run:

```bash
cd /home/example-user/dev/kol-wallet-hunter/web
npm run dev:tailnet
```

Then open the Home Dashboard tile, or visit:

```text
http://private-host.example.invalid:4200
```

This still serves the same local dashboard/API. It binds to all interfaces only
so tailnet devices can reach it; it does not add deployment, auth, trading,
signing, outbound alerts, or secret-value display.

No provider API keys are required — the dashboard renders the committed
fixture run at `tests/fixtures/record-out/run_20260826T171025_dd2bf0c1/` out
of the box, and will also pick up anything written to `reports/` at the
project root by `khunt run`.

## What it does

The dashboard is a static React + TypeScript app served by Vite, plus a small
dev-only middleware (`web/server/apiPlugin.ts`) that exposes a local API:

- `GET /api/runs` — list run directories found under `reports/` and
  `tests/fixtures/record-out/`.
- `GET /api/runs/:runId` — `run.json`, `wallets.csv`/`events.csv` (parsed to
  JSON), and `report.md` for one run.
- `GET /api/runs/:runId/evidence/:wallet` — raw evidence markdown for one
  wallet.
- `GET /api/doctor` — shells out to `uv run khunt --json doctor` in the
  project root and returns its JSON output verbatim. This command only ever
  reports environment variable **presence** (`true`/`false`), never values —
  the dashboard does not read or display secret values anywhere.
- `POST /api/actions/run-fixture` — runs the fixed committed replay fixture
  command and writes a new local `reports/<run_id>/` folder. This is the only
  write path; it cannot accept arbitrary shell arguments and uses
  `--cache-mode replay`.

There is no dashboard database, no auth, and no deployment config. This is
meant to be run on a developer machine and nowhere else.

## Sections

1. **Actions** — generate a safe demo replay report or refresh the run list.
2. **Overview** — run id, start time, cache mode, event/wallet counts,
   warnings, raw `report.md`.
3. **Live readiness** — click "Run khunt doctor" to see capability
   GO/NO-GO, which provider each capability would use, and which env var
   names (never values) are blocking anything.
4. **Events** — the event table from `events.csv`.
5. **Wallet rankings** — the ranked wallet table from `wallets.csv`
   (score, class, base-rate denominator, lag survival, ROI, copy PnL).
6. **Wallet detail** — click a wallet row to load its evidence markdown
   from `evidence/<wallet>.md`.

## Build check

```bash
npm run build
```

Runs the TypeScript project build (`tsc -b`) and a production Vite build.
This is a correctness check (type errors, bundling) — you don't need the
build output to use the dashboard locally; `npm run dev` is enough.
