"""Record / replay / live API cache.

The contract that keeps the test suite honest:

    replay + cache miss  ->  ReplayCacheMiss   (never a network call)
    record               ->  network, then persist
    live                 ->  network, read cache first, persist

Credentials are never part of the cache key and never part of the stored body,
because fixtures derived from this table get committed to git.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from dataclasses import dataclass, field
from typing import Any

from .errors import ReplayCacheMiss
from .lib.timeutil import iso, utcnow
from .models import CacheMode

# Request keys that must never influence the cache key or be persisted.
_SECRET_KEYS = {"api_key", "apikey", "key", "token", "authorization", "x-api-key", "auth", "secret"}


def scrub(params: Any) -> Any:
    """Recursively drop credential-shaped entries from a params structure."""
    if isinstance(params, dict):
        return {k: scrub(v) for k, v in sorted(params.items()) if k.lower() not in _SECRET_KEYS}
    if isinstance(params, (list, tuple)):
        return [scrub(v) for v in params]
    return params


def params_hash(params: Any) -> str:
    """Stable hash of scrubbed request params. Sorted keys => run-to-run stable."""
    payload = json.dumps(scrub(params), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    writes: int = 0
    by_provider: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "writes": self.writes,
            "by_provider": dict(sorted(self.by_provider.items())),
        }


class ApiCache:
    """Content-addressed store over the `api_cache` table."""

    def __init__(self, conn: sqlite3.Connection, mode: CacheMode = CacheMode.REPLAY) -> None:
        self.conn = conn
        self.mode = CacheMode(mode)
        self.stats = CacheStats()

    # -- reads -------------------------------------------------------------- #
    def get(self, provider: str, endpoint: str, params: Any) -> Any | None:
        phash = params_hash(params)
        row = self.conn.execute(
            "SELECT status, body FROM api_cache WHERE provider=? AND endpoint=? AND params_hash=?",
            (provider, endpoint, phash),
        ).fetchone()
        if row is None:
            self.stats.misses += 1
            return None
        self.stats.hits += 1
        self.stats.by_provider[provider] = self.stats.by_provider.get(provider, 0) + 1
        return json.loads(zlib.decompress(row["body"]).decode("utf8"))

    def require(self, provider: str, endpoint: str, params: Any) -> Any:
        """Replay-mode read. Raises rather than returning None — this is the gate."""
        hit = self.get(provider, endpoint, params)
        if hit is None:
            raise ReplayCacheMiss(provider, endpoint, params_hash(params))
        return hit

    # -- writes ------------------------------------------------------------- #
    def put(self, provider: str, endpoint: str, params: Any, body: Any, status: int = 200) -> None:
        payload = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()
        self.conn.execute(
            "INSERT INTO api_cache(provider, endpoint, params_hash, fetched_at, status, body) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(provider, endpoint, params_hash) DO UPDATE SET "
            "fetched_at=excluded.fetched_at, status=excluded.status, body=excluded.body",
            (provider, endpoint, params_hash(params), iso(utcnow()), status, zlib.compress(payload, 6)),
        )
        self.stats.writes += 1

    # -- ops ---------------------------------------------------------------- #
    def summary(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT provider, endpoint, COUNT(*) AS n, SUM(LENGTH(body)) AS bytes, "
            "MIN(fetched_at) AS oldest, MAX(fetched_at) AS newest "
            "FROM api_cache GROUP BY provider, endpoint ORDER BY provider, endpoint"
        ).fetchall()
        return [dict(r) for r in rows]

    def prune(self, before_iso: str) -> int:
        cur = self.conn.execute("DELETE FROM api_cache WHERE fetched_at < ?", (before_iso,))
        return cur.rowcount or 0

    def export(self) -> list[dict[str, Any]]:
        """Dump to JSON-serialisable records for committing as fixtures.

        Bodies are exported decompressed so the fixtures are reviewable in a diff.
        A binary blob nobody can read is a fixture nobody audits.
        """
        rows = self.conn.execute(
            "SELECT provider, endpoint, params_hash, status, body FROM api_cache ORDER BY provider, endpoint, params_hash"
        ).fetchall()
        return [
            {
                "provider": r["provider"],
                "endpoint": r["endpoint"],
                "params_hash": r["params_hash"],
                "status": r["status"],
                "body": json.loads(zlib.decompress(r["body"]).decode("utf8")),
            }
            for r in rows
        ]

    def load_records(self, records: list[dict[str, Any]]) -> int:
        """Load exported fixture records back into the cache table."""
        count = 0
        for rec in records:
            payload = json.dumps(rec["body"], sort_keys=True, separators=(",", ":"), default=str).encode()
            self.conn.execute(
                "INSERT INTO api_cache(provider, endpoint, params_hash, fetched_at, status, body) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(provider, endpoint, params_hash) DO UPDATE SET "
                "body=excluded.body, status=excluded.status",
                (
                    rec["provider"],
                    rec["endpoint"],
                    rec["params_hash"],
                    rec.get("fetched_at") or "1970-01-01T00:00:00Z",
                    int(rec.get("status", 200)),
                    zlib.compress(payload, 6),
                ),
            )
            count += 1
        return count
