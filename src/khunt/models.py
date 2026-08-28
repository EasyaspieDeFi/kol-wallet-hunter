"""Pydantic domain models.

These are the validation boundary. Every provider response is parsed into one of
these before it touches the pipeline — so a provider silently renaming a field
fails here with a stack trace instead of producing a quietly-wrong score.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .lib.timeutil import parse_ts


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Mutable(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CacheMode(StrEnum):
    LIVE = "live"
    RECORD = "record"
    REPLAY = "replay"


class EventStatus(StrEnum):
    PENDING = "pending"
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class WalletClass(StrEnum):
    ALPHA_CANDIDATE = "alpha_candidate"
    SNIPER_BOT = "sniper_bot"
    LIKELY_INSIDER = "likely_insider"
    INFRASTRUCTURE = "infrastructure"
    NOISE = "noise"


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


def _ts(value: Any) -> datetime | None:
    return None if value is None else parse_ts(value)


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #


class TokenCandidate(Frozen):
    mint: str
    symbol: str | None = None
    name: str | None = None
    pair_address: str | None = None
    dex: str | None = None
    quote_mint: str | None = None
    liquidity_usd: float = 0.0
    volume_24h_usd: float = 0.0
    pair_created_at: datetime | None = None

    _v_created = field_validator("pair_created_at", mode="before")(_ts)


class Resolution(Frozen):
    mint: str | None
    confidence: float = Field(ge=0.0, le=1.0)
    method: str
    alternatives: tuple[TokenCandidate, ...] = ()
    note: str | None = None

    @property
    def ok(self) -> bool:
        return self.mint is not None


class ProviderContract(Frozen):
    """What an adapter needs, and what it promises to return.

    Declared next to the adapter so "the docs say we read `Trade.Account.Owner`"
    and "the query actually asks for Owner" cannot drift apart unnoticed:
    `tests/unit/test_provider_contract.py` asserts every declared response field
    appears in the request the adapter sends.

    `verified_live` stays False until a real credential has produced a real row.
    It is not a TODO marker — `doctor` prints it, so a live GO is never claimed
    on the strength of a docs page.
    """

    provider: str
    capability: str
    endpoint: str
    required_env: str | None = None
    request_fields: tuple[str, ...] = ()
    response_fields: tuple[str, ...] = ()
    returns_owner: bool = False
    covers_bonding_curve: bool = False
    verified_live: bool = False
    verified_note: str | None = None


class PairInfo(Frozen):
    id: str
    mint: str
    dex: str | None = None
    pair_address: str | None = None
    quote_mint: str | None = None
    created_at: datetime | None = None
    liquidity_usd: float = 0.0
    is_bonding_curve: bool = False

    _v_created = field_validator("created_at", mode="before")(_ts)


class TokenInfo(Frozen):
    mint: str
    symbol: str | None = None
    name: str | None = None
    decimals: int | None = None
    creator: str | None = None
    created_at: datetime | None = None

    _v_created = field_validator("created_at", mode="before")(_ts)


# --------------------------------------------------------------------------- #
# Market data
# --------------------------------------------------------------------------- #


class Candle(Frozen):
    ts: datetime
    o: float
    h: float
    l: float  # noqa: E741 - matches the OHLC convention and the DB column
    c: float
    v_usd: float = 0.0
    trades: int = 0
    synthetic: bool = False  # forward-filled over a provider gap

    _v_ts = field_validator("ts", mode="before")(_ts)


class Swap(Frozen):
    sig: str
    ix_index: int = 0
    pair_id: str | None = None
    mint: str
    wallet: str  # resolved OWNER, never a token account
    signer: str | None = None
    side: Side
    base_amt: float = 0.0
    quote_amt: float = 0.0
    price_usd: float = 0.0
    ts: datetime
    slot: int | None = None
    program: str | None = None
    via_aggregator: str | None = None
    flags: tuple[str, ...] = ()

    _v_ts = field_validator("ts", mode="before")(_ts)

    @property
    def usd(self) -> float:
        """USD notional. Prefer explicit quote_amt; fall back to base * price."""
        if self.quote_amt:
            return abs(self.quote_amt)
        return abs(self.base_amt * self.price_usd)


class WalletHistoryStats(Frozen):
    """Base-rate denominator inputs. The single most important enrichment."""

    address: str
    distinct_tokens_bought: int
    total_buys: int
    first_seen_ts: datetime | None = None
    window_days: float | None = None

    _v_ts = field_validator("first_seen_ts", mode="before")(_ts)


class FundingInfo(Frozen):
    address: str
    first_funder: str | None = None
    first_funded_ts: datetime | None = None

    _v_ts = field_validator("first_funded_ts", mode="before")(_ts)


# --------------------------------------------------------------------------- #
# Events
# --------------------------------------------------------------------------- #


class EventSpec(Mutable):
    """One entry in events.yaml."""

    id: str
    mint: str | None = None
    resolvable_from: str | None = None
    symbol: str | None = None
    mention_ts: datetime | None = None
    kol: str | None = None
    pump_ts: datetime | None = None
    notes: str | None = None

    _v_mention = field_validator("mention_ts", mode="before")(_ts)
    _v_pump = field_validator("pump_ts", mode="before")(_ts)

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("event id must be non-empty")
        return v.strip()


class EventDefaults(Mutable):
    lookback_hours: float = 24.0
    forward_hours: float = 168.0
    quote_preference: list[str] = Field(default_factory=lambda: ["SOL", "USDC"])


class EventsFile(Mutable):
    version: int = 1
    defaults: EventDefaults = Field(default_factory=EventDefaults)
    events: list[EventSpec] = Field(default_factory=list)

    @field_validator("events")
    @classmethod
    def _unique_ids(cls, v: list[EventSpec]) -> list[EventSpec]:
        seen: set[str] = set()
        for spec in v:
            if spec.id in seen:
                raise ValueError(f"duplicate event id {spec.id!r}")
            seen.add(spec.id)
        return v


class PumpWindow(Frozen):
    base_ts: datetime
    pump_start_ts: datetime
    pump_peak_ts: datetime
    peak_mult: float
    window_vol_usd: float
    confirmed: bool = True
    sustain_min: int = 0
    synthetic_ratio: float = 0.0
    reject_reason: str | None = None
    scan: tuple[dict[str, Any], ...] = ()  # --explain trace

    _v1 = field_validator("base_ts", "pump_start_ts", "pump_peak_ts", mode="before")(_ts)


class EventRecord(Mutable):
    """An event after resolution + detection. This is what the DB stores."""

    id: str
    mint: str | None = None
    source: str = "manual"
    mention_id: str | None = None
    mention_ts: datetime | None = None
    pump_start_ts: datetime | None = None
    pump_peak_ts: datetime | None = None
    anchor_ts: datetime | None = None
    peak_mult: float | None = None
    window_vol_usd: float | None = None
    status: EventStatus = EventStatus.PENDING
    reject_reason: str | None = None
    kol: str | None = None
    resolve_confidence: float | None = None
    resolve_method: str | None = None
    detect_meta: dict[str, Any] = Field(default_factory=dict)

    _v = field_validator("mention_ts", "pump_start_ts", "pump_peak_ts", "anchor_ts", mode="before")(_ts)


# --------------------------------------------------------------------------- #
# Per-wallet analysis
# --------------------------------------------------------------------------- #


class WalletEvent(Mutable):
    """The unit of analysis: one wallet's participation in one event."""

    wallet: str
    event_id: str
    first_buy_ts: datetime
    first_buy_sig: str | None = None
    first_buy_slot: int | None = None
    lead_vs_mention_s: int | None = None
    lead_vs_pump_s: int | None = None
    n_buys: int = 0
    buy_usd: float = 0.0
    entry_vwap: float = 0.0
    sold_usd: float | None = None
    remaining_units: float | None = None
    exit_ts: datetime | None = None
    realized_roi: float | None = None
    peak_roi: float | None = None
    capture_ratio: float | None = None
    flags: list[str] = Field(default_factory=list)

    _v = field_validator("first_buy_ts", "exit_ts", mode="before")(_ts)


class WalletContext(Mutable):
    """Everything enrichment learned about a wallet, independent of any event."""

    address: str
    first_seen_ts: datetime | None = None
    first_funder: str | None = None
    first_funded_ts: datetime | None = None
    cluster_id: str | None = None
    cluster_size: int = 1
    distinct_tokens_bought: int | None = None  # base-rate denominator; None = unenriched
    total_buys: int | None = None
    window_days: float | None = None
    is_infrastructure: bool = False
    label: str | None = None
    label_source: str | None = None

    _v = field_validator("first_seen_ts", "first_funded_ts", mode="before")(_ts)

    @property
    def enriched(self) -> bool:
        return self.distinct_tokens_bought is not None

    @property
    def tokens_per_day(self) -> float:
        if not self.distinct_tokens_bought or not self.window_days:
            return 0.0
        return self.distinct_tokens_bought / max(self.window_days, 1e-9)


class Classification(Frozen):
    wallet_class: WalletClass
    flags: dict[str, bool]
    reasons: tuple[str, ...] = ()


class CopyTrade(Frozen):
    event_id: str
    skipped: str | None = None
    entry_ts: datetime | None = None
    px_in: float | None = None
    px_out: float | None = None
    pnl_usd: float = 0.0
    pnl_zero_lag_usd: float = 0.0
    exit_reason: str | None = None
    impact_bps: float = 0.0

    _v = field_validator("entry_ts", mode="before")(_ts)


class CopyResult(Frozen):
    wallet: str
    lag_s: float
    size_usd: float
    copy_pnl_usd: float = 0.0
    copy_win_rate: float = 0.0
    copy_max_dd: float = 0.0
    capital_req_usd: float = 0.0
    lag_survival: float = 0.0
    n_trades: int = 0
    skipped: int = 0
    not_copyable: bool = False
    trades: tuple[CopyTrade, ...] = ()
    lag_sweep: tuple[dict[str, float], ...] = ()


class WalletScore(Mutable):
    run_id: str
    wallet: str
    cluster_id: str | None = None
    cluster_size: int = 1
    n_events: int = 0
    base_rate_denom: int | None = None
    precision_raw: float = 0.0
    precision_shrunk: float = 0.0
    median_lead_pump_s: int | None = None
    median_lead_mention_s: int | None = None
    median_roi: float | None = None
    roi_iqr: float | None = None
    capture_ratio: float | None = None
    copy_pnl_usd: float | None = None
    copy_win_rate: float | None = None
    copy_max_dd: float | None = None
    lag_survival: float | None = None
    wallet_class: WalletClass = WalletClass.NOISE
    flags: dict[str, bool] = Field(default_factory=dict)
    components: dict[str, Any] = Field(default_factory=dict)
    score: float = 0.0
    rank: int | None = None
    event_ids: list[str] = Field(default_factory=list)
