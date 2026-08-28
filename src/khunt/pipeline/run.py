"""Full-pipeline orchestration: events.yaml -> reports/<run_id>/.

Read-only end to end. The only side effects are the SQLite DB and the report
directory. There is no code path from here to a transaction.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from ..cache import ApiCache
from ..config import Settings
from ..db import transaction, upsert
from ..errors import KhuntError
from ..lib.timeutil import iso, to_utc, utcnow
from ..models import (
    CacheMode,
    CopyResult,
    EventRecord,
    EventsFile,
    EventStatus,
    PairInfo,
    WalletClass,
    WalletContext,
    WalletEvent,
)
from ..providers.registry import RECOMMENDED_LIVE_CAPABILITIES, Registry
from . import buyers as buyers_mod
from . import candles as candles_mod
from . import enrich as enrich_mod
from . import report as report_mod
from .classify import classify_wallet
from .detect import detect_pump
from .exits import apply_exits, fetch_sell_swaps
from .resolve import pairs_for_mint, reference_pair, resolve_mint
from .score import score_wallets
from .simulate import simulate_copy, sweep_lag


def load_events_file(path: Path) -> EventsFile:
    """Load `events.yaml`, or a `.csv` seed via the stricter seed validator.

    CSV goes through `pipeline.seed` rather than a second parser: a spreadsheet
    is where hand-entered timestamps and duplicated pumps come from, and those
    must be rejected before they reach the pipeline, not after.
    """
    path = Path(path)
    if path.suffix.lower() == ".csv":
        from .seed import to_events_file, validate_seed

        report, specs = validate_seed(path)
        if not report.ok:
            detail = "\n".join(f"  {issue}" for issue in report.errors[:20])
            raise KhuntError(f"{path} failed seed validation ({len(report.errors)} error(s)):\n{detail}")
        return to_events_file(specs)

    raw = yaml.safe_load(path.read_text(encoding="utf8")) or {}
    return EventsFile.model_validate(raw)


def make_run_id(config_hash: str, event_ids: list[str], now: datetime | None = None) -> str:
    """Deterministic when `now` is pinned — the determinism test relies on that."""
    stamp = to_utc(now) if now else utcnow()
    digest = hashlib.sha256(("|".join(sorted(event_ids)) + config_hash).encode()).hexdigest()[:8]
    return f"run_{stamp.strftime('%Y%m%dT%H%M%S')}_{digest}"


@dataclass
class RunResult:
    run_id: str
    out_dir: Path
    events: list[EventRecord] = field(default_factory=list)
    scores: list = field(default_factory=list)
    excluded: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    buyer_counts: dict[str, int] = field(default_factory=dict)


def _persist_event(conn: sqlite3.Connection, event: EventRecord) -> None:
    import json

    upsert(
        conn,
        "event",
        {
            "id": event.id,
            "mint": event.mint,
            "source": event.source,
            "mention_id": event.mention_id,
            "kol": event.kol,
            "mention_ts": iso(event.mention_ts),
            "pump_start_ts": iso(event.pump_start_ts),
            "pump_peak_ts": iso(event.pump_peak_ts),
            "anchor_ts": iso(event.anchor_ts),
            "peak_mult": event.peak_mult,
            "window_vol_usd": event.window_vol_usd,
            "status": event.status.value,
            "reject_reason": event.reject_reason,
            "resolve_confidence": event.resolve_confidence,
            "resolve_method": event.resolve_method,
            "detect_meta_json": json.dumps(event.detect_meta, sort_keys=True, default=str),
        },
        ["id"],
    )


def _persist_wallet_event(conn: sqlite3.Connection, we: WalletEvent) -> None:
    import json

    upsert(
        conn,
        "wallet_event",
        {
            "wallet": we.wallet,
            "event_id": we.event_id,
            "first_buy_ts": iso(we.first_buy_ts),
            "first_buy_sig": we.first_buy_sig,
            "first_buy_slot": we.first_buy_slot,
            "lead_vs_mention_s": we.lead_vs_mention_s,
            "lead_vs_pump_s": we.lead_vs_pump_s,
            "n_buys": we.n_buys,
            "buy_usd": we.buy_usd,
            "entry_vwap": we.entry_vwap,
            "sold_usd": we.sold_usd,
            "remaining_units": we.remaining_units,
            "exit_ts": iso(we.exit_ts),
            "realized_roi": we.realized_roi,
            "peak_roi": we.peak_roi,
            "capture_ratio": we.capture_ratio,
            "flags_json": json.dumps(sorted(we.flags)),
        },
        ["wallet", "event_id"],
    )


def prepare_event(
    registry: Registry,
    settings: Settings,
    spec,
    *,
    frames: dict[str, pd.DataFrame],
    pairs_by_event: dict[str, list[PairInfo]],
) -> EventRecord:
    """Resolve -> pairs -> candles -> detect. Returns a fully-populated record."""
    event = EventRecord(
        id=spec.id,
        mint=spec.mint,
        kol=spec.kol,
        mention_ts=spec.mention_ts,
        pump_start_ts=spec.pump_ts,
        source="manual",
    )

    if not event.mint:
        resolution = resolve_mint(
            registry,
            settings,
            text=spec.resolvable_from,
            symbol=spec.symbol,
            at_ts=spec.mention_ts,
        )
        event.mint = resolution.mint
        event.resolve_confidence = resolution.confidence
        event.resolve_method = resolution.method
        if resolution.method == "ambiguous" or not resolution.ok:
            event.status = EventStatus.AMBIGUOUS
            event.reject_reason = resolution.note or "unresolved"
            return event
    else:
        event.resolve_confidence = 1.0
        event.resolve_method = "explicit_mint"

    pairs = pairs_for_mint(registry, event.mint)
    pairs_by_event[event.id] = pairs
    ref = reference_pair(pairs)
    event.status = EventStatus.RESOLVED

    anchor = buyers_mod.anchor_for(event)
    if anchor is None and ref is not None:
        anchor = to_utc(ref.created_at) if ref.created_at else None
    if anchor is None:
        event.status = EventStatus.REJECTED
        event.reject_reason = "no anchor: neither mention_ts nor pump_ts supplied and no pair birth"
        return event

    series = candles_mod.fetch_window(registry, event.mint, anchor, settings, pairs)
    df = candles_mod.to_frame(series)
    frames[event.id] = df

    detect_cfg = {**settings.detect, "max_synthetic_ratio": settings.candles.get("max_synthetic_ratio", 0.30)}
    window = detect_pump(
        df,
        detect_cfg,
        mention_ts=event.mention_ts,
        liquidity_usd=ref.liquidity_usd if ref else None,
    )

    event.detect_meta = {
        "liquidity_usd": ref.liquidity_usd if ref else 0.0,
        "reference_pair": ref.id if ref else None,
        "pair_created_at": iso(ref.created_at) if ref and ref.created_at else None,
        "n_pairs": len(pairs),
        "has_bonding_curve": any(p.is_bonding_curve for p in pairs),
        "synthetic_ratio": round(window.synthetic_ratio, 4),
        "sustain_min": window.sustain_min,
        "scan": [dict(s) for s in window.scan],
    }

    if not window.confirmed:
        event.status = EventStatus.REJECTED
        event.reject_reason = window.reject_reason
        event.anchor_ts = anchor
        return event

    event.pump_start_ts = window.pump_start_ts
    event.pump_peak_ts = window.pump_peak_ts
    event.peak_mult = window.peak_mult
    event.window_vol_usd = window.window_vol_usd
    event.anchor_ts = buyers_mod.anchor_for(event) or anchor
    event.status = EventStatus.CONFIRMED
    return event


def run_pipeline(
    conn: sqlite3.Connection,
    settings: Settings,
    registry: Registry,
    cache: ApiCache,
    events_path: Path,
    out_dir: Path,
    *,
    now: datetime | None = None,
    simulate_lag_sweep: bool = True,
) -> RunResult:
    # A live run with no trade-source credential does not fail — it produces a
    # report ranking nothing, with the reason buried in `warnings`. Check first,
    # so the failure costs one line instead of a full pass over the corpus.
    if cache.mode is CacheMode.LIVE:
        registry.require_live_ready()
        for readiness in registry.live_readiness():
            if readiness.capability in RECOMMENDED_LIVE_CAPABILITIES and not readiness.ready:
                registry.warnings.append(
                    f"live run degraded: no credential for {readiness.capability} "
                    f"(set one of {', '.join(readiness.unblocked_by) or 'a provider key'}); "
                    "affected wallets are excluded from ranking, not scored optimistically"
                )

    spec_file = load_events_file(events_path)
    reference_now = to_utc(now) if now else utcnow()
    run_id = make_run_id(settings.config_hash(), [e.id for e in spec_file.events], reference_now)

    frames: dict[str, pd.DataFrame] = {}
    pairs_by_event: dict[str, list[PairInfo]] = {}
    events: list[EventRecord] = []
    all_wallet_events: list[WalletEvent] = []
    buyer_counts: dict[str, int] = {}

    for spec in spec_file.events:
        try:
            event = prepare_event(registry, settings, spec, frames=frames, pairs_by_event=pairs_by_event)
        except KhuntError as exc:
            event = EventRecord(id=spec.id, mint=spec.mint, status=EventStatus.REJECTED, reject_reason=str(exc)[:300])
        events.append(event)

        if event.status is not EventStatus.CONFIRMED:
            continue

        swaps = buyers_mod.fetch_buy_swaps(registry, event, pairs_by_event.get(event.id, []), settings)
        wallet_events = buyers_mod.extract_early_buyers(swaps, event, settings)
        buyer_counts[event.id] = len(wallet_events)

        short = buyers_mod.shortlist(wallet_events, int(settings.buyers.get("shortlist_per_event", 500)))
        sells = fetch_sell_swaps(
            registry, event, pairs_by_event.get(event.id, []), settings, {w.wallet for w in short}
        )
        apply_exits(short, sells, event, frames.get(event.id, pd.DataFrame()))
        all_wallet_events.extend(short)

    events_by_id = {e.id: e for e in events}

    t_from, t_to = enrich_mod.study_window(all_wallet_events, settings)
    addresses = sorted({we.wallet for we in all_wallet_events})
    contexts: dict[str, WalletContext] = enrich_mod.enrich_wallets(
        registry, settings, addresses, t_from=t_from, t_to=t_to
    )
    contexts = enrich_mod.build_clusters(contexts, all_wallet_events, settings)

    by_wallet: dict[str, list[WalletEvent]] = {}
    for we in all_wallet_events:
        by_wallet.setdefault(we.wallet, []).append(we)

    classifications: dict[str, WalletClass] = {}
    reasons: dict[str, list[str]] = {}
    for wallet, evs in by_wallet.items():
        result = classify_wallet(contexts[wallet], evs, events_by_id, settings)
        classifications[wallet] = result.wallet_class
        reasons[wallet] = list(result.reasons)

    scores, excluded = score_wallets(
        run_id, all_wallet_events, contexts, events_by_id, settings,
        classifications=classifications, now=reference_now,
    )

    copies: dict[str, CopyResult] = {}
    for s in scores:
        result = simulate_copy(s.wallet, by_wallet[s.wallet], events_by_id, frames, settings)
        if simulate_lag_sweep:
            result = result.model_copy(
                update={"lag_sweep": tuple(sweep_lag(s.wallet, by_wallet[s.wallet], events_by_id, frames, settings))}
            )
        copies[s.wallet] = result
        s.copy_pnl_usd = result.copy_pnl_usd
        s.copy_win_rate = result.copy_win_rate
        s.copy_max_dd = result.copy_max_dd
        s.lag_survival = result.lag_survival

    with transaction(conn):
        for event in events:
            _persist_event(conn, event)
        for we in all_wallet_events:
            _persist_wallet_event(conn, we)
        upsert(
            conn,
            "run",
            {
                "id": run_id,
                "started_at": iso(reference_now),
                "finished_at": iso(reference_now),
                "config_hash": settings.config_hash(),
                "providers_json": __import__("json").dumps(settings.providers, sort_keys=True),
                "event_count": len(events),
                "cost_usd": 0.0,
                "cache_mode": cache.mode.value,
                "warnings_json": __import__("json").dumps(sorted(set(registry.warnings))),
            },
            ["id"],
        )

    out = Path(out_dir) / run_id
    (out / "evidence").mkdir(parents=True, exist_ok=True)

    report_mod.write_wallets_csv(out / "wallets.csv", scores, copies)
    report_mod.write_events_csv(out / "events.csv", events, buyer_counts)
    (out / "report.md").write_text(
        report_mod.render_report(
            run_id, scores, events, copies,
            excluded=excluded, warnings=list(registry.warnings), buyer_counts=buyer_counts,
        ),
        encoding="utf8",
    )
    for s in scores:
        (out / "evidence" / f"{s.wallet}.md").write_text(
            report_mod.render_evidence(s, by_wallet[s.wallet], events_by_id, copies.get(s.wallet), reasons.get(s.wallet, [])),
            encoding="utf8",
        )
    report_mod.write_run_json(
        out / "run.json",
        {
            "run_id": run_id,
            "config_hash": settings.config_hash(),
            "cache_mode": cache.mode.value,
            "started_at": iso(reference_now),
            "events": {"supplied": len(events), "confirmed": sum(1 for e in events if e.status is EventStatus.CONFIRMED)},
            "wallets": {"ranked": len(scores), "excluded": len(excluded)},
            "providers": settings.providers,
            "cache": cache.stats.as_dict(),
            "network_calls": registry.transport.calls,
            "cost_usd": 0.0,
            "warnings": sorted(set(registry.warnings)),
        },
    )

    return RunResult(
        run_id=run_id, out_dir=out, events=events, scores=scores,
        excluded=excluded, warnings=list(registry.warnings), buyer_counts=buyer_counts,
    )


def ensure_replay_safe(cache: ApiCache) -> None:
    """Guard for CI: replay mode must be impossible to accidentally leave."""
    if cache.mode is not CacheMode.REPLAY:
        raise KhuntError(f"expected replay mode, got {cache.mode.value}")


def default_window(settings: Settings) -> timedelta:
    return timedelta(hours=float(settings.buyers.get("lookback_hours", 24)))


def as_dict(obj: Any) -> dict:
    return obj.model_dump() if hasattr(obj, "model_dump") else dict(obj)
