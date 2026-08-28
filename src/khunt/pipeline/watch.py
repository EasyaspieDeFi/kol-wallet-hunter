"""Phase 5 — watch mode. Evidence records only.

Hard constraints, enforced structurally rather than by policy:
  * output goes to stdout and/or a file. There is no network-delivery code path here.
  * no daemon and no background loop; one invocation performs one pass.
  * every record carries event ids, tx signatures and the score decomposition.
    A bare "wallet X is buying" is an invitation to act on noise.

Turning on outbound delivery would require a new, explicitly-flagged command and
a separate approval. It is intentionally not stubbed here.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..config import Settings
from ..db import query, upsert
from ..lib.timeutil import iso, to_utc, utcnow
from ..models import Side
from ..providers.base import TradeSource
from ..providers.registry import Registry


def watched_wallets(conn: sqlite3.Connection, run_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Top-ranked alpha candidates from the latest (or given) run."""
    if run_id is None:
        row = conn.execute("SELECT id FROM run ORDER BY started_at DESC LIMIT 1").fetchone()
        if row is None:
            return []
        run_id = row["id"]
    rows = query(
        conn,
        "SELECT wallet, score, rank, wallet_class, components_json, event_ids_json "
        "FROM wallet_score WHERE run_id=? AND wallet_class='alpha_candidate' "
        "ORDER BY rank ASC LIMIT ?",
        (run_id, int(limit)),
    )
    return [dict(r) for r in rows]


def evidence_id(wallet: str, sig: str) -> str:
    return "evd_" + hashlib.sha256(f"{wallet}|{sig}".encode()).hexdigest()[:12]


def scan_once(
    conn: sqlite3.Connection,
    registry: Registry,
    settings: Settings,
    *,
    mints: list[str],
    lookback: timedelta = timedelta(hours=1),
    run_id: str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """One pass. Returns evidence records; sends nothing anywhere."""
    reference = to_utc(now) if now else utcnow()
    watch_list = {w["wallet"]: w for w in watched_wallets(conn, run_id)}
    if not watch_list or not mints:
        return []

    source = registry.typed("trade_source", TradeSource, required=False)
    if source is None:
        return []

    records: list[dict[str, Any]] = []
    for mint in sorted(set(mints)):
        for swap in source.trades(mint, reference - lookback, reference, side=Side.BUY):
            watched = watch_list.get(swap.wallet)
            if watched is None:
                continue
            records.append(
                {
                    "id": evidence_id(swap.wallet, swap.sig),
                    "created_at": iso(reference),
                    "wallet": swap.wallet,
                    "mint": mint,
                    "sig": swap.sig,
                    "ts": iso(swap.ts),
                    "usd": round(swap.usd, 2),
                    "rank": watched.get("rank"),
                    "score": watched.get("score"),
                    "prior_events": json.loads(watched.get("event_ids_json") or "[]"),
                    "score_components": json.loads(watched.get("components_json") or "{}"),
                }
            )

    for record in records:
        upsert(
            conn,
            "watch_evidence",
            {
                "id": record["id"],
                "created_at": record["created_at"],
                "wallet": record["wallet"],
                "mint": record["mint"],
                "sig": record["sig"],
                "ts": record["ts"],
                "payload_json": json.dumps(record, sort_keys=True, default=str),
            },
            ["id"],
        )
    return sorted(records, key=lambda r: (r["ts"], r["id"]))


def write_evidence_file(path: Path, records: list[dict[str, Any]]) -> None:
    """JSONL to disk. This is the only 'delivery' mechanism that exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8") as fh:
        for record in records:
            fh.write(json.dumps(record, sort_keys=True, default=str) + "\n")
