"""Phase 4 — KOL mention feed. Integration surface and schema only.

Deliberately inert in this build:
  * no outbound posting, no DMs, no sends of any kind
  * no background monitoring; every call is one-shot and user-initiated
  * ambiguous resolutions are HELD for human confirm, never auto-accepted

The `mention` table already exists in the schema so wiring a real feed later is
an adapter, not a migration. TwitterAPI.io is dead and `TWITTERAPI_KEY` is gone;
X access is OAuth against a premium account, which does not fit the single-value
`ALLOWED_SECRET_ENV` shape every other provider uses. Phase 4 therefore needs a
different credential shape, not a renamed key.

Note that timestamping needs no credential at all: `lib.timeutil.tweet_id_to_ts`
decodes the exact post time from a status id or URL. Auth buys the tweet *text*;
khunt mostly needs *when*.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import KOLS_PATH, Settings
from ..db import upsert
from ..lib.timeutil import iso, parse_ts
from ..models import EventStatus
from ..providers.registry import Registry
from .resolve import resolve_mint


@dataclass(frozen=True)
class Mention:
    id: str
    handle: str
    tweet_id: str | None
    tweet_url: str | None
    posted_at: datetime
    text: str


def load_kols(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or KOLS_PATH
    if not target.exists():
        return []
    data = yaml.safe_load(target.read_text(encoding="utf8")) or {}
    return list(data.get("kols") or [])


def mention_id(handle: str, tweet_id: str | None, posted_at: datetime) -> str:
    seed = f"{handle}|{tweet_id or ''}|{iso(posted_at)}"
    return "mnt_" + hashlib.sha256(seed.encode()).hexdigest()[:12]


def parse_mentions(records: list[dict[str, Any]]) -> list[Mention]:
    """Normalise raw feed records (e.g. x-research JSON output) into Mentions."""
    out: list[Mention] = []
    for raw in records:
        handle = str(raw.get("handle") or raw.get("author") or "").strip()
        posted_raw = raw.get("posted_at") or raw.get("created_at") or raw.get("time")
        if not handle or posted_raw is None:
            continue
        posted_at = parse_ts(posted_raw)
        tweet_id = str(raw["tweet_id"]) if raw.get("tweet_id") else (str(raw["id"]) if raw.get("id") else None)
        out.append(
            Mention(
                id=mention_id(handle, tweet_id, posted_at),
                handle=handle if handle.startswith("@") else f"@{handle}",
                tweet_id=tweet_id,
                tweet_url=raw.get("url") or raw.get("tweet_url"),
                posted_at=posted_at,
                text=str(raw.get("text") or ""),
            )
        )
    return sorted(out, key=lambda m: (m.posted_at, m.id))


def persist_mentions(conn: sqlite3.Connection, mentions: list[Mention]) -> int:
    import json

    for m in mentions:
        kol_id = "kol_" + hashlib.sha256(m.handle.lower().encode()).hexdigest()[:10]
        upsert(conn, "kol", {"id": kol_id, "handle": m.handle, "tier": None, "added_at": iso(m.posted_at)}, ["id"])
        upsert(
            conn,
            "mention",
            {
                "id": m.id,
                "kol_id": kol_id,
                "tweet_id": m.tweet_id,
                "tweet_url": m.tweet_url,
                "posted_at": iso(m.posted_at),
                "text": m.text,
                "raw_json": json.dumps({"handle": m.handle}, sort_keys=True),
            },
            ["id"],
        )
    return len(mentions)


def mentions_to_events(
    registry: Registry,
    settings: Settings,
    mentions: list[Mention],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build an events.yaml manifest plus a held-for-review list.

    Anything that does not clear the resolution floor goes to `held`, never into
    the manifest. Auto-accepting an ambiguous ticker is how a corpus silently
    fills with the wrong token.
    """
    accepted: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []

    for m in mentions:
        resolution = resolve_mint(registry, settings, text=f"{m.text} {m.tweet_url or ''}", at_ts=m.posted_at)
        entry = {
            "id": f"evt_{m.id[4:]}",
            "mention_ts": iso(m.posted_at),
            "kol": m.handle,
            "notes": f"auto from mention {m.id}",
        }
        if resolution.ok and resolution.method != "ambiguous":
            accepted.append({**entry, "mint": resolution.mint})
        else:
            held.append(
                {
                    **entry,
                    "candidate_mint": resolution.mint,
                    "confidence": round(resolution.confidence, 4),
                    "method": resolution.method,
                    "status": EventStatus.AMBIGUOUS.value,
                    "alternatives": [
                        {"mint": c.mint, "symbol": c.symbol, "liquidity_usd": c.liquidity_usd}
                        for c in resolution.alternatives
                    ],
                }
            )

    manifest = {
        "version": 1,
        "defaults": {
            "lookback_hours": settings.buyers.get("lookback_hours", 24),
            "forward_hours": settings.buyers.get("forward_hours", 168),
            "quote_preference": ["SOL", "USDC"],
        },
        "events": accepted,
    }
    return manifest, held


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf8")
