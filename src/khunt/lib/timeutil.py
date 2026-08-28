"""Time handling. Every timestamp in this package is timezone-aware UTC.

A naive datetime is a bug, not a convenience: mixing block time (UTC) with a
provider's local-ish clock silently shifts lead times by hours, and lead time is
the signal. `to_utc` raises on naive input rather than assuming.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_DURATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smhdw])\s*$", re.IGNORECASE)
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}

# X/Twitter snowflake epoch (2010-11-04T01:42:54.657Z) in milliseconds.
_X_EPOCH_MS = 1288834974657
_TWEET_ID_RE = re.compile(r"(?:status(?:es)?/)?(\d{15,25})")


class NaiveDatetimeError(ValueError):
    """Raised when a datetime without tzinfo reaches the boundary."""


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_utc(dt: datetime | str | int | float) -> datetime:
    """Normalise an aware datetime to UTC. Rejects naive datetime objects loudly."""
    if isinstance(dt, str):
        text = dt.strip()
        normalised = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        parsed = datetime.fromisoformat(normalised)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    if isinstance(dt, (int, float)):
        seconds = dt / 1000.0 if dt > 10_000_000_000 else float(dt)
        return datetime.fromtimestamp(seconds, tz=UTC)
    if dt.tzinfo is None:
        raise NaiveDatetimeError(f"naive datetime not allowed: {dt!r}")
    return dt.astimezone(UTC)


def parse_ts(value: str | datetime | int | float) -> datetime:
    """Parse an ISO-8601 string, epoch seconds/millis, or datetime into aware UTC.

    Accepts a trailing 'Z' and offset-less ISO strings only when they carry an
    explicit offset; a bare 'YYYY-MM-DDTHH:MM' is treated as UTC because that is
    the documented `events.yaml` contract.
    """
    if isinstance(value, datetime):
        return to_utc(value)
    if isinstance(value, (int, float)):
        # Heuristic: anything past year 2286 in seconds is really milliseconds.
        seconds = value / 1000.0 if value > 10_000_000_000 else float(value)
        return datetime.fromtimestamp(seconds, tz=UTC)

    text = str(value).strip()
    if not text:
        raise ValueError("empty timestamp")
    normalised = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    dt = datetime.fromisoformat(normalised)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime | None) -> str | None:
    """Canonical serialisation: second-precision UTC with a 'Z'.

    Second precision is deliberate — it is what makes report output byte-stable
    across runs (golden tests depend on this).
    """
    if dt is None:
        return None
    return to_utc(dt).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_duration(text: str) -> timedelta:
    """'24h' -> timedelta(hours=24). Also accepts bare seconds ('45')."""
    if isinstance(text, timedelta):
        return text
    raw = str(text).strip()
    if raw.isdigit():
        return timedelta(seconds=int(raw))
    m = _DURATION_RE.match(raw)
    if not m:
        raise ValueError(f"unparseable duration {text!r} (want e.g. 45s, 24h, 7d)")
    return timedelta(seconds=float(m.group(1)) * _UNIT_SECONDS[m.group(2).lower()])


def floor_minute(dt: datetime) -> datetime:
    return to_utc(dt).replace(second=0, microsecond=0)


def min_notnull(*values: datetime | None) -> datetime | None:
    present = [to_utc(v) for v in values if v is not None]
    return min(present) if present else None


def tweet_id_to_ts(value: str | int) -> datetime:
    """Exact post time from an X status id or URL — no API call, no key.

    A snowflake id carries its own millisecond timestamp in the high bits, so a
    tweet URL alone pins the mention anchor to the millisecond. This is why
    Phase 4 needs no credential to timestamp a mention: only fetching the *text*
    of a tweet requires auth, and khunt only needs *when*.
    """
    text = str(value).strip()
    m = _TWEET_ID_RE.search(text)
    if not m:
        raise ValueError(f"no X status id found in {value!r}")
    tweet_id = int(m.group(1))
    ms = (tweet_id >> 22) + _X_EPOCH_MS
    if ms < _X_EPOCH_MS:
        raise ValueError(f"id {tweet_id} predates the X snowflake epoch")
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)
