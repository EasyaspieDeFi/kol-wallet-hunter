"""Report generation: report.md, wallets.csv, events.csv, run.json, evidence/.

Every float is rounded and every collection is sorted before serialisation. That
is what makes `khunt run` twice produce byte-identical output — the determinism
check depends on it, and non-determinism here would mean hidden state in the
scoring pipeline.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from ..lib.solana import shorten
from ..lib.timeutil import iso
from ..models import CopyResult, EventRecord, WalletClass, WalletEvent, WalletScore

WALLET_CSV_COLUMNS = [
    "rank", "wallet", "score", "wallet_class", "cluster_id", "cluster_size",
    "n_events", "base_rate_denom", "precision_raw", "precision_shrunk",
    "median_lead_pump_s", "median_lead_mention_s", "median_roi", "roi_iqr",
    "capture_ratio", "copy_pnl_usd", "copy_win_rate", "copy_max_dd", "lag_survival",
    "not_copyable", "event_ids",
]

EVENT_CSV_COLUMNS = [
    "event_id", "mint", "status", "kol", "mention_ts", "pump_start_ts", "pump_peak_ts",
    "anchor_ts", "peak_mult", "window_vol_usd", "buyer_count", "reject_reason",
    "resolve_confidence", "resolve_method",
]


def _r(value: Any, digits: int = 6) -> Any:
    """Round floats for byte-stable serialisation; pass everything else through."""
    if isinstance(value, float):
        return round(value, digits)
    return value


def write_wallets_csv(path: Path, scores: list[WalletScore], copies: dict[str, CopyResult]) -> None:
    with path.open("w", newline="", encoding="utf8") as fh:
        writer = csv.DictWriter(fh, fieldnames=WALLET_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for s in sorted(scores, key=lambda r: (r.rank or 10**9, r.wallet)):
            copy = copies.get(s.wallet)
            writer.writerow(
                {
                    "rank": s.rank,
                    "wallet": s.wallet,
                    "score": _r(s.score),
                    "wallet_class": s.wallet_class.value,
                    "cluster_id": s.cluster_id,
                    "cluster_size": s.cluster_size,
                    "n_events": s.n_events,
                    "base_rate_denom": s.base_rate_denom,
                    "precision_raw": _r(s.precision_raw),
                    "precision_shrunk": _r(s.precision_shrunk),
                    "median_lead_pump_s": s.median_lead_pump_s,
                    "median_lead_mention_s": s.median_lead_mention_s,
                    "median_roi": _r(s.median_roi),
                    "roi_iqr": _r(s.roi_iqr),
                    "capture_ratio": _r(s.capture_ratio),
                    "copy_pnl_usd": _r(copy.copy_pnl_usd) if copy else None,
                    "copy_win_rate": _r(copy.copy_win_rate) if copy else None,
                    "copy_max_dd": _r(copy.copy_max_dd) if copy else None,
                    "lag_survival": _r(copy.lag_survival) if copy else None,
                    "not_copyable": copy.not_copyable if copy else None,
                    "event_ids": "|".join(sorted(s.event_ids)),
                }
            )


def write_events_csv(path: Path, events: list[EventRecord], buyer_counts: dict[str, int]) -> None:
    with path.open("w", newline="", encoding="utf8") as fh:
        writer = csv.DictWriter(fh, fieldnames=EVENT_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for e in sorted(events, key=lambda x: x.id):
            writer.writerow(
                {
                    "event_id": e.id,
                    "mint": e.mint,
                    "status": e.status.value,
                    "kol": e.kol,
                    "mention_ts": iso(e.mention_ts),
                    "pump_start_ts": iso(e.pump_start_ts),
                    "pump_peak_ts": iso(e.pump_peak_ts),
                    "anchor_ts": iso(e.anchor_ts),
                    "peak_mult": _r(e.peak_mult, 4),
                    "window_vol_usd": _r(e.window_vol_usd, 2),
                    "buyer_count": buyer_counts.get(e.id, 0),
                    "reject_reason": e.reject_reason,
                    "resolve_confidence": _r(e.resolve_confidence, 4),
                    "resolve_method": e.resolve_method,
                }
            )


def _wallet_row(s: WalletScore, copy: CopyResult | None) -> str:
    lead = f"{s.median_lead_pump_s}s" if s.median_lead_pump_s is not None else "—"
    roi = f"{s.median_roi:+.2f}x" if s.median_roi is not None else "—"
    survival = f"{copy.lag_survival:.2f}" if copy else "—"
    pnl = f"${copy.copy_pnl_usd:+.0f}" if copy else "—"
    note = " ⚠︎not-copyable" if copy and copy.not_copyable else ""
    return (
        f"| {s.rank} | `{shorten(s.wallet, 6)}` | {s.score:.4f} | {s.n_events}/{s.base_rate_denom} "
        f"| {s.precision_shrunk:.3f} | {lead} | {roi} | {survival} | {pnl}{note} |"
    )


def render_report(
    run_id: str,
    scores: list[WalletScore],
    events: list[EventRecord],
    copies: dict[str, CopyResult],
    *,
    excluded: dict[str, str],
    warnings: list[str],
    buyer_counts: dict[str, int],
) -> str:
    confirmed = [e for e in events if e.status.value == "confirmed"]
    by_class: dict[WalletClass, list[WalletScore]] = {}
    for s in scores:
        by_class.setdefault(s.wallet_class, []).append(s)

    lines: list[str] = [
        f"# KOL-Pump Wallet Report — `{run_id}`",
        "",
        "> Research output. Not trading advice, not a shopping list, and explicitly "
        "not a set of copy targets. See the caveats at the bottom before acting on anything here.",
        "",
        "## Corpus",
        "",
        f"- Events supplied: **{len(events)}**",
        f"- Events confirmed as pumps: **{len(confirmed)}**",
        f"- Wallets ranked: **{len(scores)}**",
        f"- Wallets excluded: **{len(excluded)}**",
        "",
    ]

    if len(confirmed) < 20:
        lines += [
            f"> **Statistical warning.** {len(confirmed)} confirmed events is below the ~20–30 floor "
            "where these scores stop being noise dressed as signal. Treat every ranking below as "
            "a hypothesis to test, not a finding.",
            "",
        ]

    header = (
        "| # | wallet | score | events/base | precision | lead vs pump | median ROI | lag survival | copy PnL |\n"
        "|---|---|---|---|---|---|---|---|---|"
    )

    alpha = by_class.get(WalletClass.ALPHA_CANDIDATE, [])
    lines += ["## Alpha candidates", ""]
    if alpha:
        lines += [header] + [_wallet_row(s, copies.get(s.wallet)) for s in alpha] + [""]
    else:
        lines += ["_No wallet cleared the ranking gates._", ""]

    insiders = by_class.get(WalletClass.LIKELY_INSIDER, [])
    if insiders:
        lines += [
            "## Likely insiders — NOT copy targets",
            "",
            "These score highest and are the worst thing to copy: their edge is access you cannot "
            "reproduce, and the follower flow they exit into would be yours.",
            "",
            header,
        ] + [_wallet_row(s, copies.get(s.wallet)) for s in insiders] + [""]

    bots = by_class.get(WalletClass.SNIPER_BOT, [])
    if bots:
        lines += [
            "## Sniper bots — informational",
            "",
            "Reproducible only with equivalent infrastructure. Listed so they are visibly excluded "
            "rather than quietly mixed into the ranking.",
            "",
            header,
        ] + [_wallet_row(s, copies.get(s.wallet)) for s in bots] + [""]

    lines += ["## Events", "", "| event | mint | status | peak | buyers | note |", "|---|---|---|---|---|---|"]
    for e in sorted(events, key=lambda x: x.id):
        peak = f"{e.peak_mult:.2f}x" if e.peak_mult else "—"
        note = e.reject_reason or ""
        lines.append(
            f"| `{e.id}` | `{shorten(e.mint or '—', 6)}` | {e.status.value} | {peak} "
            f"| {buyer_counts.get(e.id, 0)} | {note} |"
        )
    lines.append("")

    if excluded:
        lines += ["## Excluded wallets", "", "| wallet | reason |", "|---|---|"]
        counts: dict[str, int] = {}
        for reason in excluded.values():
            key = reason.split("(")[0].strip()
            counts[key] = counts.get(key, 0) + 1
        for reason, count in sorted(counts.items()):
            lines.append(f"| _{count} wallets_ | {reason} |")
        lines.append("")

    if warnings:
        lines += ["## Run warnings", ""] + [f"- {w}" for w in sorted(set(warnings))] + [""]

    lines += [
        "## Caveats",
        "",
        "- **Survivorship bias.** Only tokens that pumped are studied. A wallet's failed buys are "
        "invisible except through the base-rate denominator, which is why an unenriched wallet is "
        "excluded rather than ranked.",
        "- **Adversarial setting.** A wallet profitable enough to detect is profitable enough to "
        "notice it is being copied. Farming copiers is a known, cheap play.",
        "- **Insider flags are statistical inference, not evidence.** Internal use only.",
        "- **Lag survival is the copyability gate**, not the score. A high score with low survival "
        "means they were right and you still would not have made money.",
        "",
    ]
    return "\n".join(lines)


def render_evidence(
    score: WalletScore,
    wallet_events: list[WalletEvent],
    events: dict[str, EventRecord],
    copy: CopyResult | None,
    reasons: list[str],
) -> str:
    lines = [
        f"# Wallet `{score.wallet}`",
        "",
        f"- Class: **{score.wallet_class.value}**",
        f"- Score: **{score.score:.4f}** (rank {score.rank})",
        f"- Base rate: {score.n_events} qualifying / {score.base_rate_denom} distinct tokens bought",
        f"- Shrunk precision: {score.precision_shrunk:.4f} (raw {score.precision_raw:.4f})",
        f"- Cluster: `{score.cluster_id}` (size {score.cluster_size})",
        "",
        "## Why this classification",
        "",
    ]
    lines += [f"- {r}" for r in reasons] or ["- (no reasons recorded)"]

    lines += [
        "",
        "## Events",
        "",
        "| event | first buy | tx | lead vs pump | lead vs mention | bought | entry | realized | peak | capture |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for we in sorted(wallet_events, key=lambda w: w.first_buy_ts):
        lines.append(
            f"| `{we.event_id}` | {iso(we.first_buy_ts)} | `{shorten(we.first_buy_sig or '—', 6)}` "
            f"| {we.lead_vs_pump_s if we.lead_vs_pump_s is not None else '—'}s "
            f"| {we.lead_vs_mention_s if we.lead_vs_mention_s is not None else '—'}s "
            f"| ${we.buy_usd:,.0f} | {we.entry_vwap:.8f} "
            f"| {f'{we.realized_roi:+.2f}x' if we.realized_roi is not None else '—'} "
            f"| {f'{we.peak_roi:+.2f}x' if we.peak_roi is not None else '—'} "
            f"| {f'{we.capture_ratio:.2f}' if we.capture_ratio is not None else '—'} |"
        )

    if copy:
        lines += [
            "",
            "## Copy simulation",
            "",
            f"- Lag modelled: **{copy.lag_s:.0f}s**, size ${copy.size_usd:,.0f}",
            f"- PnL: **${copy.copy_pnl_usd:+,.2f}** over {copy.n_trades} trades ({copy.skipped} skipped)",
            f"- Win rate: {copy.copy_win_rate:.2%} · max drawdown ${copy.copy_max_dd:,.2f}",
            f"- **Lag survival: {copy.lag_survival:.2f}**"
            + ("  ← below floor: NOT COPYABLE" if copy.not_copyable else ""),
            "",
        ]
        if copy.lag_sweep:
            lines += ["### Latency sensitivity", "", "| lag | copy PnL | win rate | survival |", "|---|---|---|---|"]
            for point in copy.lag_sweep:
                lines.append(
                    f"| {point['lag_s']:.0f}s | ${point['copy_pnl_usd']:+,.2f} "
                    f"| {point['win_rate']:.2%} | {point['lag_survival']:.2f} |"
                )
            lines.append("")

    lines += ["## Score components", "", "```json", json.dumps(score.components, indent=2, sort_keys=True), "```", ""]
    return "\n".join(lines)


def write_run_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf8")
