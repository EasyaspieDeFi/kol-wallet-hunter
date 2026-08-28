"""SQLite storage. WAL mode, foreign keys on, everything in transactions.

The `api_cache` table doubles as the replay fixture source, which is why bodies
are compressed and why nothing resembling an auth header is ever written to it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS run (
  id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
  config_hash TEXT NOT NULL, providers_json TEXT NOT NULL,
  event_count INT, cost_usd REAL, cache_mode TEXT, notes TEXT, warnings_json TEXT);

CREATE TABLE IF NOT EXISTS api_cache (
  provider TEXT, endpoint TEXT, params_hash TEXT,
  fetched_at TEXT, status INT, body BLOB,
  PRIMARY KEY (provider, endpoint, params_hash));

CREATE TABLE IF NOT EXISTS token (
  mint TEXT PRIMARY KEY, symbol TEXT, name TEXT, decimals INT,
  creator TEXT, created_at TEXT, resolved_via TEXT, confidence REAL, raw_json TEXT);

CREATE TABLE IF NOT EXISTS pair (
  id TEXT PRIMARY KEY, mint TEXT NOT NULL,
  dex TEXT, pair_address TEXT, quote_mint TEXT, created_at TEXT,
  liquidity_usd_at_anchor REAL, is_bonding_curve INT DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_pair_mint ON pair(mint);

CREATE TABLE IF NOT EXISTS kol (id TEXT PRIMARY KEY, handle TEXT UNIQUE, tier TEXT, added_at TEXT);

CREATE TABLE IF NOT EXISTS mention (
  id TEXT PRIMARY KEY, kol_id TEXT REFERENCES kol(id),
  tweet_id TEXT UNIQUE, tweet_url TEXT, posted_at TEXT, text TEXT, raw_json TEXT);

CREATE TABLE IF NOT EXISTS event (
  id TEXT PRIMARY KEY, mint TEXT,
  source TEXT CHECK(source IN ('manual','kol_mention')),
  mention_id TEXT REFERENCES mention(id),
  kol TEXT,
  mention_ts TEXT, pump_start_ts TEXT, pump_peak_ts TEXT, anchor_ts TEXT,
  peak_mult REAL, window_vol_usd REAL,
  status TEXT CHECK(status IN ('pending','resolved','ambiguous','confirmed','rejected')),
  reject_reason TEXT, resolve_confidence REAL, resolve_method TEXT, detect_meta_json TEXT);

CREATE TABLE IF NOT EXISTS candle (
  pair_id TEXT, ts TEXT, o REAL, h REAL, l REAL, c REAL,
  v_usd REAL, trades INT, synthetic INT DEFAULT 0, PRIMARY KEY (pair_id, ts));

CREATE TABLE IF NOT EXISTS swap (
  sig TEXT, ix_index INT, pair_id TEXT, mint TEXT,
  wallet TEXT NOT NULL, signer TEXT,
  side TEXT CHECK(side IN ('buy','sell')),
  base_amt REAL, quote_amt REAL, price_usd REAL,
  ts TEXT NOT NULL, slot INT, program TEXT, via_aggregator TEXT, flags_json TEXT,
  PRIMARY KEY (sig, ix_index));
CREATE INDEX IF NOT EXISTS idx_swap_mint_ts ON swap(mint, ts);
CREATE INDEX IF NOT EXISTS idx_swap_wallet ON swap(wallet, mint);

CREATE TABLE IF NOT EXISTS wallet (
  address TEXT PRIMARY KEY, first_seen_ts TEXT, first_funder TEXT,
  first_funded_ts TEXT, cluster_id TEXT, cluster_size INT DEFAULT 1,
  distinct_tokens_bought INT, total_buys INT, window_days REAL,
  is_infrastructure INT DEFAULT 0, label TEXT, label_source TEXT);

CREATE TABLE IF NOT EXISTS wallet_event (
  wallet TEXT, event_id TEXT,
  first_buy_ts TEXT, first_buy_sig TEXT, first_buy_slot INT,
  lead_vs_mention_s INT, lead_vs_pump_s INT,
  n_buys INT, buy_usd REAL, entry_vwap REAL,
  sold_usd REAL, remaining_units REAL, exit_ts TEXT,
  realized_roi REAL, peak_roi REAL, capture_ratio REAL, flags_json TEXT,
  PRIMARY KEY (wallet, event_id));
CREATE INDEX IF NOT EXISTS idx_we_event ON wallet_event(event_id);

CREATE TABLE IF NOT EXISTS wallet_score (
  run_id TEXT, wallet TEXT, cluster_id TEXT, cluster_size INT,
  n_events INT, base_rate_denom INT, precision_raw REAL, precision_shrunk REAL,
  median_lead_pump_s INT, median_lead_mention_s INT,
  median_roi REAL, roi_iqr REAL, capture_ratio REAL,
  copy_pnl_usd REAL, copy_win_rate REAL, copy_max_dd REAL, lag_survival REAL,
  wallet_class TEXT, flags_json TEXT, components_json TEXT,
  score REAL, rank INT, event_ids_json TEXT,
  PRIMARY KEY (run_id, wallet));

CREATE TABLE IF NOT EXISTS watch_evidence (
  id TEXT PRIMARY KEY, created_at TEXT, wallet TEXT, mint TEXT,
  sig TEXT, ts TEXT, payload_json TEXT);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    """Open (creating if needed) the DB with the pragmas this project relies on."""
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )


def open_db(path: Path | str) -> sqlite3.Connection:
    conn = connect(path)
    migrate(conn)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Atomic unit. Finalisation must never leave a half-written run behind."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def upsert(conn: sqlite3.Connection, table: str, row: dict[str, Any], keys: list[str]) -> None:
    """Idempotent write. Re-running any stage must not duplicate or corrupt rows."""
    cols = list(row.keys())
    placeholders = ", ".join("?" for _ in cols)
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in keys)
    conflict = ", ".join(keys)
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
    sql += f" ON CONFLICT({conflict}) DO UPDATE SET {updates}" if updates else f" ON CONFLICT({conflict}) DO NOTHING"
    conn.execute(sql, [row[c] for c in cols])


def query(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    return list(conn.execute(sql, params).fetchall())


def query_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> sqlite3.Row | None:
    return conn.execute(sql, params).fetchone()
