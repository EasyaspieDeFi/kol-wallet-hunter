"""khunt CLI.

Every command is read-only and idempotent. There is deliberately no `buy`,
`sell`, `trade`, `execute`, `follow`, or `auto-buy` verb, and no `--send`
anywhere; tests/safety/test_no_trading.py asserts that none of those ever
appear as registered commands.
"""

from __future__ import annotations

import json as jsonlib
import sqlite3
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from . import warehouse as warehouse_mod
from .cache import ApiCache
from .config import load_settings
from .db import open_db, query
from .errors import KhuntError
from .lib.timeutil import iso, parse_duration, parse_ts
from .models import CacheMode, EventStatus
from .pipeline import buyers as buyers_mod
from .pipeline import candles as candles_mod
from .pipeline import enrich as enrich_mod
from .pipeline import kolfeed, watch
from .pipeline import seed as seed_mod
from .pipeline.classify import classify_wallet
from .pipeline.detect import detect_pump
from .pipeline.resolve import pairs_for_mint, reference_pair, resolve_mint
from .pipeline.run import load_events_file, prepare_event, run_pipeline
from .pipeline.simulate import simulate_copy, sweep_lag
from .providers.registry import REQUIRED_LIVE_CAPABILITIES, build_registry

app = typer.Typer(
    name="khunt",
    help="Research-only Solana KOL-pump wallet analysis. Read-only: no trading, no signing.",
    no_args_is_help=True,
    add_completion=False,
)
events_app = typer.Typer(help="Event management", no_args_is_help=True)
cache_app = typer.Typer(help="API cache operations", no_args_is_help=True)
kol_app = typer.Typer(help="Phase 4 KOL feed (stub: no outbound sends)", no_args_is_help=True)
warehouse_app = typer.Typer(
    help="Heavy-dataset planning (stub: reports only, ingests nothing)", no_args_is_help=True
)
app.add_typer(events_app, name="events")
app.add_typer(cache_app, name="cache")
app.add_typer(kol_app, name="kol")
app.add_typer(warehouse_app, name="warehouse")

console = Console()


class Ctx:
    """Resolved global state, built once per invocation."""

    def __init__(self, db: Path, config: Path | None, cache_mode: str, json_out: bool, verbose: bool):
        self.settings = load_settings(config)
        self.conn: sqlite3.Connection = open_db(db)
        self.cache = ApiCache(self.conn, CacheMode(cache_mode))
        self.registry = build_registry(self.settings, self.cache)
        self.json_out = json_out
        self.verbose = verbose

    def emit(self, payload: Any, table: Table | None = None) -> None:
        if self.json_out or table is None:
            console.print_json(jsonlib.dumps(payload, default=str, sort_keys=True))
        else:
            console.print(table)


@app.callback()
def main(
    ctx: typer.Context,
    db: Path = typer.Option(Path("khunt.sqlite"), "--db", help="SQLite database path"),
    config: Path | None = typer.Option(None, "--config", help="Config YAML (defaults to config/default.yaml)"),
    cache_mode: str = typer.Option("replay", "--cache-mode", help="live | record | replay"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON instead of tables"),
    verbose: bool = typer.Option(False, "--verbose", help="Verbose errors"),
    max_cost_usd: float = typer.Option(None, "--max-cost-usd", help="Hard abort above this projected spend"),
) -> None:
    overrides = {"limits": {"max_cost_usd": max_cost_usd}} if max_cost_usd is not None else None
    if overrides:
        ctx.obj = Ctx(db, config, cache_mode, json_out, verbose)
        ctx.obj.settings.raw.setdefault("limits", {})["max_cost_usd"] = max_cost_usd
    else:
        ctx.obj = Ctx(db, config, cache_mode, json_out, verbose)


# --------------------------------------------------------------------------- #
# ops
# --------------------------------------------------------------------------- #


@app.command()
def doctor(ctx: typer.Context) -> None:
    """Provider reachability, key PRESENCE, and per-capability live GO/NO-GO.

    Never prints a secret value — only env var names and a present/absent bit.
    The live verdict is the same in every cache mode: replay makes every
    provider "available", which is correct offline and no answer at all to
    "would this work with a real key?".
    """
    c: Ctx = ctx.obj
    rows = c.registry.status()
    presence = c.settings.presence()
    readiness = c.registry.live_readiness()
    required_blocked = [
        r for r in readiness if r.capability in REQUIRED_LIVE_CAPABILITIES and not r.ready
    ]

    payload = {
        "cache_mode": c.cache.mode.value,
        "config": str(c.settings.config_path),
        "config_hash": c.settings.config_hash(),
        "key_presence": presence,
        "providers": rows,
        "missing_keys": sorted(k for k, present in presence.items() if not present),
        "live_readiness": [r.as_dict() for r in readiness],
        "live_go": not required_blocked,
        "live_blocked_by": sorted({env for r in required_blocked for env in r.unblocked_by}),
    }
    if c.json_out:
        c.emit(payload)
        return

    table = Table(title=f"khunt doctor  (cache-mode={c.cache.mode.value})")
    for column in ("provider", "env var", "key present", "available", "capabilities", "contract verified"):
        table.add_column(column)
    for row in rows:
        table.add_row(
            str(row["provider"]),
            str(row["env"]),
            "yes" if row["key_present"] else "NO",
            "yes" if row["available"] else "no",
            ", ".join(row["capabilities"]) or "—",
            "yes" if row["contract_verified_live"] else ("unverified" if row["contract"] else "—"),
        )
    console.print(table)

    live = Table(title="live readiness (as if --cache-mode live)")
    for column in ("capability", "required", "live", "would use", "blocked by"):
        live.add_column(column)
    for r in readiness:
        required = r.capability in REQUIRED_LIVE_CAPABILITIES
        live.add_row(
            r.capability,
            "yes" if required else "no",
            "[green]GO[/green]" if r.ready else ("[red]NO-GO[/red]" if required else "[yellow]degraded[/yellow]"),
            r.ready_with or "—",
            ", ".join(r.blocked) or "—",
        )
    console.print(live)

    missing = payload["missing_keys"]
    if missing:
        console.print(f"[yellow]Missing keys:[/yellow] {', '.join(missing)} (values are never read or printed)")
    if required_blocked:
        console.print(
            f"[red]Live mode NO-GO.[/red] Set one of: {', '.join(payload['live_blocked_by']) or '(none)'}. "
            "See docs/early-buyer-contract.md."
        )
    else:
        console.print("[green]Live mode GO[/green] for all required capabilities.")


@app.command()
def resolve(
    ctx: typer.Context,
    symbol: str = typer.Option(None, "--symbol", help="Ticker, e.g. '$MOON'"),
    tweet: str = typer.Option(None, "--tweet", help="Tweet URL or raw text"),
    at: str = typer.Option(None, "--at", help="Mention timestamp, ISO-8601"),
) -> None:
    """Resolve a ticker/URL/text to a mint with a confidence and alternatives."""
    c: Ctx = ctx.obj
    result = resolve_mint(
        c.registry, c.settings, text=tweet, symbol=symbol, at_ts=parse_ts(at) if at else None
    )
    c.emit(
        {
            "mint": result.mint,
            "confidence": round(result.confidence, 4),
            "method": result.method,
            "note": result.note,
            "alternatives": [
                {"mint": a.mint, "symbol": a.symbol, "liquidity_usd": a.liquidity_usd,
                 "volume_24h_usd": a.volume_24h_usd, "pair_created_at": iso(a.pair_created_at)}
                for a in result.alternatives
            ],
        }
    )


# --------------------------------------------------------------------------- #
# events
# --------------------------------------------------------------------------- #


@events_app.command("validate")
def events_validate(
    ctx: typer.Context,
    path: Path = typer.Argument(..., help="events.yaml or events.csv seed file"),
    min_events: int = typer.Option(
        seed_mod.MIN_USEFUL_EVENTS, "--min-events", help="Warn below this many valid events"
    ),
) -> None:
    """Schema-check a seed file OFFLINE. No provider is contacted, nothing is stored.

    Exits 1 on any error, so this can gate a corpus before it costs API calls.
    Checks required fields, UTC-explicit timestamps, mint format, and duplicates
    (both by id and by mint+anchor).
    """
    c: Ctx = ctx.obj
    try:
        report, specs = seed_mod.validate_seed(path, min_events=min_events)
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    payload = {**report.as_dict(), "valid_events": len(specs)}
    if c.json_out:
        c.emit(payload)
    else:
        table = Table(title=f"seed validation — {path} ({report.rows} rows, {len(specs)} valid)")
        for column in ("level", "row", "event", "field", "message"):
            table.add_column(column)
        for issue in report.issues:
            colour = "red" if issue.level == "error" else "yellow"
            table.add_row(
                f"[{colour}]{issue.level}[/{colour}]",
                str(issue.row or "—"),
                issue.event_id or "—",
                issue.field or "—",
                issue.message,
            )
        if report.issues:
            console.print(table)
        verdict = "[green]OK[/green]" if report.ok else f"[red]{len(report.errors)} error(s)[/red]"
        console.print(f"{verdict} — {len(specs)} valid events, {len(report.warnings)} warning(s)")

    if not report.ok:
        raise typer.Exit(code=1)


@events_app.command("import")
def events_import(ctx: typer.Context, path: Path = typer.Argument(..., help="events.yaml or events.csv")) -> None:
    """Validate and upsert events. Ambiguous resolutions are reported, not accepted."""
    c: Ctx = ctx.obj
    from .pipeline.run import _persist_event

    spec_file = load_events_file(path)
    frames: dict = {}
    pairs: dict = {}
    summary = []
    for spec in spec_file.events:
        record = prepare_event(c.registry, c.settings, spec, frames=frames, pairs_by_event=pairs)
        _persist_event(c.conn, record)
        summary.append({"id": record.id, "mint": record.mint, "status": record.status.value,
                        "confidence": record.resolve_confidence, "note": record.reject_reason})
    c.emit({"imported": len(summary), "events": summary})


@events_app.command("list")
def events_list(ctx: typer.Context, status: str = typer.Option(None, "--status")) -> None:
    """List stored events, optionally filtered by status."""
    c: Ctx = ctx.obj
    sql = "SELECT id, mint, status, kol, mention_ts, pump_start_ts, peak_mult, reject_reason FROM event"
    params: tuple = ()
    if status:
        sql += " WHERE status=?"
        params = (EventStatus(status).value,)
    rows = [dict(r) for r in query(c.conn, sql + " ORDER BY id", params)]

    if c.json_out:
        c.emit(rows)
        return
    table = Table(title="events")
    for column in ("id", "mint", "status", "kol", "pump_start", "peak", "note"):
        table.add_column(column)
    for r in rows:
        table.add_row(r["id"], (r["mint"] or "—")[:12], r["status"], r["kol"] or "—",
                      r["pump_start_ts"] or "—",
                      f"{r['peak_mult']:.2f}x" if r["peak_mult"] else "—", r["reject_reason"] or "")
    console.print(table)


# --------------------------------------------------------------------------- #
# per-stage
# --------------------------------------------------------------------------- #


def _load_event(c: Ctx, event_id: str):
    from .models import EventRecord

    row = query(c.conn, "SELECT * FROM event WHERE id=?", (event_id,))
    if not row:
        raise typer.BadParameter(f"unknown event {event_id!r}; run `khunt events import` first")
    r = dict(row[0])
    return EventRecord(
        id=r["id"], mint=r["mint"], kol=r["kol"], mention_ts=r["mention_ts"],
        pump_start_ts=r["pump_start_ts"], pump_peak_ts=r["pump_peak_ts"], anchor_ts=r["anchor_ts"],
        peak_mult=r["peak_mult"], window_vol_usd=r["window_vol_usd"],
        status=EventStatus(r["status"] or "pending"), reject_reason=r["reject_reason"],
        resolve_confidence=r["resolve_confidence"], resolve_method=r["resolve_method"],
        detect_meta=jsonlib.loads(r["detect_meta_json"] or "{}"),
    )


@app.command()
def candles(ctx: typer.Context, event: str = typer.Option(..., "--event")) -> None:
    """Fetch and store the 1m candle series for an event."""
    c: Ctx = ctx.obj
    record = _load_event(c, event)
    pairs = pairs_for_mint(c.registry, record.mint) if record.mint else []
    anchor = buyers_mod.anchor_for(record)
    if anchor is None:
        raise typer.BadParameter(f"{event} has no anchor timestamp")
    series = candles_mod.fetch_window(c.registry, record.mint, anchor, c.settings, pairs)
    df = candles_mod.to_frame(series)
    for candle in series:
        c.conn.execute(
            "INSERT INTO candle(pair_id, ts, o, h, l, c, v_usd, trades, synthetic) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(pair_id, ts) DO UPDATE SET c=excluded.c, v_usd=excluded.v_usd",
            (record.mint, iso(candle.ts), candle.o, candle.h, candle.l, candle.c,
             candle.v_usd, candle.trades, int(candle.synthetic)),
        )
    c.emit({"event": event, "candles": len(series), "rows": len(df),
            "synthetic_ratio": round(candles_mod.synthetic_ratio(df), 4),
            "from": iso(series[0].ts) if series else None, "to": iso(series[-1].ts) if series else None})


@app.command()
def detect(
    ctx: typer.Context,
    event: str = typer.Option(..., "--event"),
    explain: bool = typer.Option(False, "--explain", help="Print the full window scan"),
) -> None:
    """Run pump-window detection for one event."""
    c: Ctx = ctx.obj
    record = _load_event(c, event)
    pairs = pairs_for_mint(c.registry, record.mint) if record.mint else []
    anchor = buyers_mod.anchor_for(record)
    if anchor is None:
        raise typer.BadParameter(f"{event} has no anchor timestamp")
    df = candles_mod.to_frame(candles_mod.fetch_window(c.registry, record.mint, anchor, c.settings, pairs))
    ref = reference_pair(pairs)
    cfg = {**c.settings.detect, "max_synthetic_ratio": c.settings.candles.get("max_synthetic_ratio", 0.30)}
    window = detect_pump(df, cfg, mention_ts=record.mention_ts,
                         liquidity_usd=ref.liquidity_usd if ref else None)
    payload = {
        "event": event, "confirmed": window.confirmed, "reject_reason": window.reject_reason,
        "pump_start_ts": iso(window.pump_start_ts), "pump_peak_ts": iso(window.pump_peak_ts),
        "peak_mult": round(window.peak_mult, 4), "window_vol_usd": round(window.window_vol_usd, 2),
        "sustain_min": window.sustain_min, "synthetic_ratio": round(window.synthetic_ratio, 4),
    }
    if explain:
        payload["scan"] = [dict(s) for s in window.scan]
    c.emit(payload)


@app.command()
def buyers(
    ctx: typer.Context,
    event: str = typer.Option(..., "--event"),
    lookback: str = typer.Option(None, "--lookback", help="e.g. 24h"),
    limit: int = typer.Option(20, "--limit"),
) -> None:
    """List early buyers for an event, infrastructure filtered out."""
    c: Ctx = ctx.obj
    record = _load_event(c, event)
    pairs = pairs_for_mint(c.registry, record.mint) if record.mint else []
    span = parse_duration(lookback) if lookback else None
    swaps = buyers_mod.fetch_buy_swaps(c.registry, record, pairs, c.settings, lookback=span)
    infra = buyers_mod.infrastructure_addresses(
        swaps, c.settings, float(c.settings.buyers.get("infra_share_threshold", 0.2))
    )
    wallet_events = buyers_mod.extract_early_buyers(swaps, record, c.settings, infra=infra)[:limit]

    rows = [{"wallet": w.wallet, "first_buy_ts": iso(w.first_buy_ts), "sig": w.first_buy_sig,
             "lead_vs_pump_s": w.lead_vs_pump_s, "lead_vs_mention_s": w.lead_vs_mention_s,
             "n_buys": w.n_buys, "buy_usd": round(w.buy_usd, 2)} for w in wallet_events]
    if c.json_out:
        c.emit({"event": event, "swaps": len(swaps), "infrastructure_filtered": len(infra), "buyers": rows})
        return
    table = Table(title=f"early buyers — {event} ({len(infra)} infra addresses filtered)")
    for column in ("wallet", "first buy", "lead vs pump", "buys", "usd"):
        table.add_column(column)
    for r in rows:
        table.add_row(r["wallet"], r["first_buy_ts"], f"{r['lead_vs_pump_s']}s", str(r["n_buys"]),
                      f"${r['buy_usd']:,.0f}")
    console.print(table)


@app.command()
def enrich(ctx: typer.Context, event: str = typer.Option(..., "--event")) -> None:
    """Fetch base rates and funding info for an event's buyers."""
    c: Ctx = ctx.obj
    record = _load_event(c, event)
    pairs = pairs_for_mint(c.registry, record.mint) if record.mint else []
    swaps = buyers_mod.fetch_buy_swaps(c.registry, record, pairs, c.settings)
    wallet_events = buyers_mod.extract_early_buyers(swaps, record, c.settings)
    short = buyers_mod.shortlist(wallet_events, int(c.settings.buyers.get("shortlist_per_event", 500)))
    t_from, t_to = enrich_mod.study_window(short, c.settings)
    contexts = enrich_mod.enrich_wallets(
        c.registry, c.settings, [w.wallet for w in short], t_from=t_from, t_to=t_to
    )
    contexts = enrich_mod.build_clusters(contexts, short, c.settings)
    enriched = sum(1 for x in contexts.values() if x.enriched)
    c.emit({"event": event, "wallets": len(contexts), "enriched": enriched,
            "unenriched_excluded_from_ranking": len(contexts) - enriched,
            "clusters": len({x.cluster_id for x in contexts.values()}),
            "warnings": sorted(set(c.registry.warnings))})


@app.command()
def score(
    ctx: typer.Context,
    events: str = typer.Option("all", "--events"),
    run: str = typer.Option(None, "--run"),
) -> None:
    """Score wallets across stored events. Unenriched wallets are excluded."""
    c: Ctx = ctx.obj
    rows = query(c.conn, "SELECT wallet, event_id, score FROM wallet_score WHERE run_id=?", (run,)) if run else []
    if rows:
        c.emit([dict(r) for r in rows])
        return
    c.emit({
        "hint": "scoring runs inside `khunt run`, which needs the full buyer + enrichment chain",
        "events_selector": events,
        "stored_wallet_events": query(c.conn, "SELECT COUNT(*) AS n FROM wallet_event")[0]["n"],
    })


@app.command()
def classify(
    ctx: typer.Context,
    wallet: str = typer.Option(..., "--wallet"),
    why: bool = typer.Option(False, "--why", help="Print every flag and its evidence"),
) -> None:
    """Classify a wallet: alpha_candidate | sniper_bot | likely_insider | infrastructure."""
    c: Ctx = ctx.obj
    from .models import WalletContext, WalletEvent

    rows = query(c.conn, "SELECT * FROM wallet_event WHERE wallet=? ORDER BY event_id", (wallet,))
    if not rows:
        raise typer.BadParameter(f"no stored events for wallet {wallet}")
    wallet_events = [
        WalletEvent(wallet=r["wallet"], event_id=r["event_id"], first_buy_ts=r["first_buy_ts"],
                    first_buy_sig=r["first_buy_sig"], first_buy_slot=r["first_buy_slot"],
                    lead_vs_mention_s=r["lead_vs_mention_s"], lead_vs_pump_s=r["lead_vs_pump_s"],
                    n_buys=r["n_buys"], buy_usd=r["buy_usd"], entry_vwap=r["entry_vwap"],
                    realized_roi=r["realized_roi"], peak_roi=r["peak_roi"], capture_ratio=r["capture_ratio"])
        for r in rows
    ]
    wrow = query(c.conn, "SELECT * FROM wallet WHERE address=?", (wallet,))
    ctx_obj = WalletContext(address=wallet)
    if wrow:
        w = dict(wrow[0])
        ctx_obj = WalletContext(
            address=wallet, first_seen_ts=w["first_seen_ts"], first_funder=w["first_funder"],
            first_funded_ts=w["first_funded_ts"], cluster_id=w["cluster_id"],
            cluster_size=w["cluster_size"] or 1, distinct_tokens_bought=w["distinct_tokens_bought"],
            total_buys=w["total_buys"], window_days=w["window_days"],
            is_infrastructure=bool(w["is_infrastructure"]), label=w["label"],
        )
    ctx_obj.is_infrastructure = ctx_obj.is_infrastructure or c.settings.is_infrastructure(wallet)

    events_by_id = {e.id: e for e in (_load_event(c, r["event_id"]) for r in rows)}
    result = classify_wallet(ctx_obj, wallet_events, events_by_id, c.settings)
    payload = {"wallet": wallet, "class": result.wallet_class.value, "n_events": len(wallet_events),
               "base_rate_denom": ctx_obj.distinct_tokens_bought}
    if why:
        payload["flags"] = result.flags
        payload["reasons"] = list(result.reasons)
    c.emit(payload)


@app.command()
def simulate(
    ctx: typer.Context,
    wallet: str = typer.Option(..., "--wallet"),
    lag: str = typer.Option("45s", "--lag"),
    size_usd: float = typer.Option(500.0, "--size-usd"),
    sweep: bool = typer.Option(False, "--sweep-lag"),
) -> None:
    """Simulate copying a wallet. Reports lag_survival: how much edge survives you."""
    c: Ctx = ctx.obj
    from .models import WalletEvent

    rows = query(c.conn, "SELECT * FROM wallet_event WHERE wallet=? ORDER BY event_id", (wallet,))
    if not rows:
        raise typer.BadParameter(f"no stored events for wallet {wallet}")
    wallet_events = [
        WalletEvent(wallet=r["wallet"], event_id=r["event_id"], first_buy_ts=r["first_buy_ts"],
                    entry_vwap=r["entry_vwap"], buy_usd=r["buy_usd"], n_buys=r["n_buys"])
        for r in rows
    ]
    events_by_id = {}
    frames = {}
    for r in rows:
        record = _load_event(c, r["event_id"])
        events_by_id[record.id] = record
        pairs = pairs_for_mint(c.registry, record.mint) if record.mint else []
        anchor = buyers_mod.anchor_for(record)
        if anchor:
            frames[record.id] = candles_mod.to_frame(
                candles_mod.fetch_window(c.registry, record.mint, anchor, c.settings, pairs)
            )

    result = simulate_copy(wallet, wallet_events, events_by_id, frames, c.settings,
                           lag_s=parse_duration(lag).total_seconds(), size_usd=size_usd)
    payload = {
        "wallet": wallet, "lag_s": result.lag_s, "size_usd": result.size_usd,
        "copy_pnl_usd": round(result.copy_pnl_usd, 2), "win_rate": round(result.copy_win_rate, 4),
        "max_drawdown_usd": round(result.copy_max_dd, 2), "lag_survival": round(result.lag_survival, 4),
        "not_copyable": result.not_copyable, "n_trades": result.n_trades, "skipped": result.skipped,
    }
    if sweep:
        payload["lag_sweep"] = sweep_lag(wallet, wallet_events, events_by_id, frames, c.settings, size_usd=size_usd)
    c.emit(payload)


# --------------------------------------------------------------------------- #
# pipeline + reporting
# --------------------------------------------------------------------------- #


@app.command()
def report(
    ctx: typer.Context,
    run: str = typer.Option(..., "--run"),
    out: Path = typer.Option(Path("reports"), "--out"),
) -> None:
    """Re-render reports for a stored run."""
    c: Ctx = ctx.obj
    rows = query(c.conn, "SELECT * FROM run WHERE id=?", (run,))
    if not rows:
        raise typer.BadParameter(f"unknown run {run!r}")
    target = out / run
    c.emit({"run": run, "out": str(target),
            "note": "report artefacts are written by `khunt run`; this command inspects a stored run",
            "stored": dict(rows[0])})


@app.command("run")
def run_cmd(
    ctx: typer.Context,
    events: Path = typer.Option(..., "--events", help="events.yaml"),
    out: Path = typer.Option(Path("reports"), "--out"),
) -> None:
    """Full pipeline: resolve -> candles -> detect -> buyers -> enrich -> score -> report."""
    c: Ctx = ctx.obj
    result = run_pipeline(c.conn, c.settings, c.registry, c.cache, events, out)
    c.emit({
        "run_id": result.run_id, "out_dir": str(result.out_dir),
        "events": len(result.events),
        "confirmed": sum(1 for e in result.events if e.status is EventStatus.CONFIRMED),
        "ranked_wallets": len(result.scores), "excluded_wallets": len(result.excluded),
        "warnings": sorted(set(result.warnings)),
    })


# --------------------------------------------------------------------------- #
# cache
# --------------------------------------------------------------------------- #


@cache_app.command("stats")
def cache_stats(ctx: typer.Context) -> None:
    """Cache contents by provider and endpoint."""
    c: Ctx = ctx.obj
    rows = c.cache.summary()
    if c.json_out:
        c.emit({"mode": c.cache.mode.value, "entries": rows,
                "total": sum(int(r["n"]) for r in rows), "session": c.cache.stats.as_dict()})
        return
    table = Table(title=f"api_cache (mode={c.cache.mode.value})")
    for column in ("provider", "endpoint", "entries", "bytes", "oldest", "newest"):
        table.add_column(column)
    for r in rows:
        table.add_row(r["provider"], r["endpoint"], str(r["n"]), str(r["bytes"] or 0),
                      r["oldest"] or "—", r["newest"] or "—")
    console.print(table)


@cache_app.command("prune")
def cache_prune(ctx: typer.Context, before: str = typer.Option(..., "--before", help="ISO timestamp")) -> None:
    """Delete cache entries older than a timestamp."""
    c: Ctx = ctx.obj
    c.emit({"deleted": c.cache.prune(iso(parse_ts(before)))})


@cache_app.command("export-fixture")
def cache_export(
    ctx: typer.Context,
    out: Path = typer.Option(..., "--out", help="Destination JSON file"),
) -> None:
    """Export the cache as reviewable JSON fixtures (credentials never stored)."""
    c: Ctx = ctx.obj
    records = c.cache.export()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(jsonlib.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf8")
    c.emit({"exported": len(records), "path": str(out)})


# --------------------------------------------------------------------------- #
# Phase 4 / 5 stubs
# --------------------------------------------------------------------------- #


@kol_app.command("sync")
def kol_sync(
    ctx: typer.Context,
    source: Path = typer.Option(None, "--source", help="JSON file of mention records (from x-research)"),
    since: str = typer.Option("30d", "--since"),
    manifest: Path = typer.Option(Path("events.generated.yaml"), "--manifest"),
) -> None:
    """Build an events manifest from KOL mentions. Reads only; sends nothing.

    Ambiguous resolutions are held for human confirmation, never auto-accepted.
    """
    c: Ctx = ctx.obj
    if source is None or not source.exists():
        c.emit({"status": "stub", "since": since,
                "note": "supply --source with x-research JSON output; no live polling is performed",
                "kols_configured": len(kolfeed.load_kols())})
        return
    mentions = kolfeed.parse_mentions(jsonlib.loads(source.read_text(encoding="utf8")))
    kolfeed.persist_mentions(c.conn, mentions)
    built, held = kolfeed.mentions_to_events(c.registry, c.settings, mentions)
    kolfeed.write_manifest(manifest, built)
    c.emit({"mentions": len(mentions), "accepted": len(built["events"]),
            "held_for_confirm": len(held), "manifest": str(manifest), "held": held})


@app.command("watch")
def watch_cmd(
    ctx: typer.Context,
    mints: str = typer.Option("", "--mints", help="Comma-separated mints to scan"),
    lookback: str = typer.Option("1h", "--lookback"),
    run: str = typer.Option(None, "--run"),
    out: Path = typer.Option(None, "--out", help="Write evidence JSONL here"),
) -> None:
    """One-shot evidence scan for watched wallets. stdout/file only — sends nothing.

    There is no delivery code path in this command: no Telegram, no webhook, no
    outbound HTTP. Enabling delivery would require a separate approved command.
    """
    c: Ctx = ctx.obj
    targets = [m.strip() for m in mints.split(",") if m.strip()]
    records = watch.scan_once(
        c.conn, c.registry, c.settings, mints=targets, lookback=parse_duration(lookback), run_id=run
    )
    if out:
        watch.write_evidence_file(out, records)
    c.emit({"scanned_mints": len(targets), "evidence_records": len(records),
            "delivery": "none (stdout/file only)", "out": str(out) if out else None,
            "records": records})


# --------------------------------------------------------------------------- #
# warehouse (planning stub)
# --------------------------------------------------------------------------- #


@warehouse_app.command("plan")
def warehouse_plan(
    ctx: typer.Context,
    dataset_gb: float = typer.Option(300.0, "--dataset-gb", help="Raw archive size to plan for"),
    path: Path = typer.Option(Path("."), "--path", help="Volume to measure headroom against"),
    headroom_gb: float = typer.Option(
        warehouse_mod.DEFAULT_HEADROOM_GB, "--headroom-gb", help="Free space to leave behind"
    ),
) -> None:
    """Where should a heavy dataset live? Planning only — downloads NOTHING.

    Reports local disk headroom against the working-set estimate and recommends
    a backend. No ingestion path exists in this build; every backend reports
    `not_configured`. See docs/heavy-data.md.
    """
    c: Ctx = ctx.obj
    result = warehouse_mod.plan(dataset_gb, path=path, headroom_gb=headroom_gb)
    if c.json_out:
        c.emit(result)
        return

    disk = result["disk"]
    console.print(
        f"[bold]{result['verdict']}[/bold]\n"
        f"disk {disk['path']}: {disk['free_gb']} GB free of {disk['total_gb']} GB ({disk['used_pct']}% used)"
    )
    table = Table(title="recommended backends (all report not_configured — nothing is implemented)")
    for column in ("backend", "status", "when to use", "rough cost", "caveat"):
        table.add_column(column)
    for backend in result["backends"]:
        table.add_row(
            str(backend["backend"]), str(backend["status"]), str(backend["when_to_use"]),
            str(backend["rough_cost"]), str(backend["caveat"]),
        )
    console.print(table)
    console.print(f"[dim]ingestion: {result['ingestion']} — see {result['docs']}[/dim]")


@warehouse_app.command("status")
def warehouse_status(
    ctx: typer.Context,
    path: Path = typer.Option(Path("."), "--path", help="Volume to measure"),
) -> None:
    """Warehouse configuration and disk headroom. Always inert; ingests nothing."""
    c: Ctx = ctx.obj
    result = warehouse_mod.status(path)
    if c.json_out:
        c.emit(result)
        return

    configured, disk = result["configured"], result["disk"]
    console.print(
        f"backend env [bold]{configured['env']}[/bold]: "
        f"{configured['backend'] or 'unset'} — status {configured['status']}\n"
        f"disk {disk['path']}: {disk['free_gb']} GB free of {disk['total_gb']} GB ({disk['used_pct']}% used)\n"
        f"ingestion supported: [red]no[/red] (planning stub only — see {result['docs']})"
    )
    table = Table(title="catalogued backends")
    for column in ("backend", "status", "when to use", "rough cost"):
        table.add_column(column)
    for backend in result["backends"]:
        table.add_row(
            str(backend["backend"]), str(backend["status"]),
            str(backend["when_to_use"]), str(backend["rough_cost"]),
        )
    console.print(table)


def entrypoint() -> None:  # pragma: no cover - console-script shim
    try:
        app()
    except KhuntError as exc:
        console.print(f"[red]{type(exc).__name__}:[/red] {exc}")
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":  # pragma: no cover
    entrypoint()
