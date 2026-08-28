"""Seed-file loading and validation for real KOL-pump events.

This is the on-ramp for a hand-curated corpus of 20-100 real events. It is
deliberately *offline*: validation touches no provider, so a analyst can fix a
spreadsheet in a tight loop before spending a single API call. Resolution and
detection still happen later, in `khunt events import` / `khunt run`.

Two checks here are stricter than the parsing layer on purpose:

  1. **Timestamps must state their offset.** `parse_ts` treats a bare
     `2026-07-14T18:32` as UTC, which is the documented `events.yaml` contract
     and the right default for a machine-generated file. For a hand-curated
     seed it is a trap: the analyst is reading a tweet timestamp in local time,
     and a silent 5-hour shift destroys every lead-time measurement in the
     study. So a seed row must carry `Z` or an explicit `+HH:MM`.
  2. **Duplicate (mint, mention_ts) pairs are errors, not warnings.** The same
     pump entered twice inflates a wallet's event count, which is the numerator
     of its precision score.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..lib.solana import is_valid_pubkey
from ..lib.timeutil import parse_ts
from ..models import EventsFile, EventSpec

#: Columns a CSV seed may contain. Anything else is an error, because a typo in
#: a header ("mention_time") would otherwise silently drop the column.
SEED_COLUMNS: tuple[str, ...] = (
    "id",
    "mint",
    "symbol",
    "resolvable_from",
    "mention_ts",
    "kol",
    "pump_ts",
    "notes",
)

#: One of these must identify the token. `mint` is strongly preferred: symbol
#: resolution is ambiguous by nature and every ambiguous row is held for human
#: confirmation anyway.
IDENTIFIER_FIELDS: tuple[str, ...] = ("mint", "symbol", "resolvable_from")

TIMESTAMP_FIELDS: tuple[str, ...] = ("mention_ts", "pump_ts")

#: Below this the scores are noise dressed as signal — the report says so too.
#: A seed file under this size validates, but says loudly that it is not a study.
MIN_USEFUL_EVENTS = 20


@dataclass(frozen=True)
class SeedIssue:
    level: str  # "error" | "warning"
    row: int | None  # 1-based row number in the source file, None for file-level
    event_id: str | None
    field: str | None
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "row": self.row,
            "event_id": self.event_id,
            "field": self.field,
            "message": self.message,
        }

    def __str__(self) -> str:
        where = f"row {self.row}" if self.row else "file"
        if self.event_id:
            where += f" ({self.event_id})"
        if self.field:
            where += f" .{self.field}"
        return f"{self.level}: {where}: {self.message}"


@dataclass(frozen=True)
class SeedReport:
    path: Path
    rows: int
    issues: tuple[SeedIssue, ...]

    @property
    def errors(self) -> tuple[SeedIssue, ...]:
        return tuple(i for i in self.issues if i.level == "error")

    @property
    def warnings(self) -> tuple[SeedIssue, ...]:
        return tuple(i for i in self.issues if i.level == "warning")

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "rows": self.rows,
            "ok": self.ok,
            "errors": [i.as_dict() for i in self.errors],
            "warnings": [i.as_dict() for i in self.warnings],
        }


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_seed_rows(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read a `.csv` or `.yaml` seed into raw row dicts plus the file header.

    Returns raw values — strings from CSV, whatever YAML produced — because
    validation needs to inspect the *literal* timestamp text to tell
    `2026-07-14T18:32Z` from `2026-07-14T18:32`.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".csv":
        with path.open(newline="", encoding="utf8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = tuple(reader.fieldnames or ())
            rows = [dict(row) for row in reader]
        return rows, {"version": 1, "_csv_fieldnames": fieldnames}

    if suffix in (".yaml", ".yml"):
        raw = yaml.safe_load(path.read_text(encoding="utf8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: YAML root must be a mapping with an `events:` list")
        events = raw.get("events")
        if not isinstance(events, list):
            raise ValueError(f"{path}: missing `events:` list")
        header = {k: v for k, v in raw.items() if k != "events"}
        return [dict(e) if isinstance(e, dict) else {"_malformed": e} for e in events], header

    raise ValueError(f"{path}: unsupported seed format {suffix!r}; use .csv, .yaml or .yml")


def _check_timestamp(raw: Any, *, field: str, row_no: int, event_id: str | None) -> list[SeedIssue]:
    """A hand-entered timestamp must state its offset. See module docstring."""
    issues: list[SeedIssue] = []
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            issues.append(
                SeedIssue("error", row_no, event_id, field, "timestamp has no timezone; use a UTC 'Z' suffix")
            )
        return issues

    text = str(raw).strip()
    try:
        parse_ts(text)
    except (ValueError, TypeError) as exc:
        issues.append(SeedIssue("error", row_no, event_id, field, f"unparseable timestamp {text!r}: {exc}"))
        return issues

    has_offset = text.endswith(("Z", "z")) or _has_explicit_offset(text)
    if not has_offset:
        issues.append(
            SeedIssue(
                "error",
                row_no,
                event_id,
                field,
                f"{text!r} has no UTC offset. A tweet timestamp read in local time and stored as "
                "UTC shifts every lead time in the study; write '2026-07-14T18:32:00Z'.",
            )
        )
    return issues


def _has_explicit_offset(text: str) -> bool:
    """True for a trailing +HH:MM / -HHMM, not for the date's own hyphens."""
    tail = text[10:]  # skip YYYY-MM-DD
    return "+" in tail or "-" in tail


def validate_seed(
    path: Path,
    *,
    min_events: int = MIN_USEFUL_EVENTS,
) -> tuple[SeedReport, list[EventSpec]]:
    """Validate a seed file offline. Returns the report and the parsed specs.

    Specs are only returned for rows that passed; a caller that wants
    all-or-nothing should check `report.ok` first.
    """
    path = Path(path)
    rows, header = read_seed_rows(path)
    issues: list[SeedIssue] = []
    specs: list[EventSpec] = []

    fieldnames = header.get("_csv_fieldnames")
    if fieldnames:
        unknown = [c for c in fieldnames if c and c not in SEED_COLUMNS]
        if unknown:
            issues.append(
                SeedIssue("error", None, None, None, f"unknown CSV column(s) {unknown}; allowed: {list(SEED_COLUMNS)}")
            )
        if "id" not in fieldnames:
            issues.append(SeedIssue("error", None, None, "id", "CSV is missing the required `id` column"))

    seen_ids: dict[str, int] = {}
    seen_pumps: dict[tuple[str, str], int] = {}

    for offset, raw_row in enumerate(rows):
        row_no = offset + 1
        if "_malformed" in raw_row:
            issues.append(SeedIssue("error", row_no, None, None, "event entry is not a mapping"))
            continue

        row = {k: v for k, v in raw_row.items() if k and not _blank(v)}
        unknown = [k for k in row if k not in SEED_COLUMNS]
        if unknown:
            issues.append(SeedIssue("error", row_no, row.get("id"), None, f"unknown field(s) {unknown}"))
            continue

        event_id = str(row.get("id") or "").strip()
        if not event_id:
            issues.append(SeedIssue("error", row_no, None, "id", "`id` is required and must be non-empty"))
            continue
        if event_id in seen_ids:
            issues.append(
                SeedIssue("error", row_no, event_id, "id", f"duplicate id, first seen at row {seen_ids[event_id]}")
            )
            continue
        seen_ids[event_id] = row_no

        row_issues: list[SeedIssue] = []

        if not any(k in row for k in IDENTIFIER_FIELDS):
            row_issues.append(
                SeedIssue(
                    "error", row_no, event_id, None,
                    f"needs one of {list(IDENTIFIER_FIELDS)} to identify the token",
                )
            )

        mint = str(row.get("mint") or "").strip()
        if mint and not is_valid_pubkey(mint):
            row_issues.append(
                SeedIssue("error", row_no, event_id, "mint", f"{mint!r} is not a 32-byte base58 Solana address")
            )
        if not mint and "symbol" in row:
            row_issues.append(
                SeedIssue(
                    "warning", row_no, event_id, "mint",
                    "resolving by symbol is ambiguous; ambiguous rows are held for human confirmation",
                )
            )

        if "mention_ts" not in row and "pump_ts" not in row:
            row_issues.append(
                SeedIssue(
                    "error", row_no, event_id, "mention_ts",
                    "needs `mention_ts` or `pump_ts`; without an anchor the buyer scan has no window",
                )
            )
        for field in TIMESTAMP_FIELDS:
            if field in row:
                row_issues.extend(_check_timestamp(row[field], field=field, row_no=row_no, event_id=event_id))

        anchor_raw = row.get("mention_ts") or row.get("pump_ts")
        if mint and anchor_raw and not any(i.level == "error" for i in row_issues):
            try:
                key = (mint, parse_ts(anchor_raw).isoformat())
            except (ValueError, TypeError):
                key = None
            if key is not None:
                if key in seen_pumps:
                    row_issues.append(
                        SeedIssue(
                            "error", row_no, event_id, "mint",
                            f"same mint and anchor as row {seen_pumps[key]}; a pump entered twice "
                            "inflates the precision numerator of every wallet in it",
                        )
                    )
                else:
                    seen_pumps[key] = row_no

        issues.extend(row_issues)
        if any(i.level == "error" for i in row_issues):
            continue

        try:
            specs.append(EventSpec.model_validate({k: v for k, v in row.items() if k in SEED_COLUMNS}))
        except Exception as exc:  # noqa: BLE001 - pydantic message is the useful part
            issues.append(SeedIssue("error", row_no, event_id, None, f"schema: {type(exc).__name__}: {exc}"))

    if not rows:
        issues.append(SeedIssue("error", None, None, None, "seed file contains no events"))
    elif len(specs) < min_events:
        issues.append(
            SeedIssue(
                "warning", None, None, None,
                f"{len(specs)} valid events is below the {min_events} needed for the scores to mean "
                "anything; below that the report itself flags the corpus as too thin",
            )
        )

    return SeedReport(path=path, rows=len(rows), issues=tuple(issues)), specs


def to_events_file(specs: list[EventSpec], *, header: dict[str, Any] | None = None) -> EventsFile:
    """Wrap validated specs in the `events.yaml` envelope the pipeline consumes."""
    payload: dict[str, Any] = {"version": 1, "events": [s.model_dump(exclude_none=True) for s in specs]}
    for key, value in (header or {}).items():
        if key in ("version", "defaults"):
            payload[key] = value
    return EventsFile.model_validate(payload)
