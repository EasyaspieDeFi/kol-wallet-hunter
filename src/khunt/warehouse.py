"""Heavy-dataset planning. Reports arithmetic; never moves a byte.

This module exists because "just download the 300 GB dump" is the expensive
wrong answer on a laptop, and the cheapest place to find that out is before the
download starts rather than 200 GB in.

**There is no ingestion path here by construction.** No S3 client, no database
driver, no HTTP call, no subprocess. `khunt warehouse plan` reads the local
disk with `shutil.disk_usage` and prints a recommendation; every backend reports
`not_configured`. Wiring a real backend is a separate, approved change, and
`tests/safety/test_no_trading.py` asserts this file stays inert until then.

The one environment variable read here, `KHUNT_WAREHOUSE_BACKEND`, is a backend
*name*, not a credential. An unrecognised value is reported as
`<unrecognised>` rather than echoed, so this command cannot become a way to
print environment contents. No DSN, connection string, or key is ever read.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

#: Non-secret selector: which backend a future ingestion change would target.
BACKEND_ENV = "KHUNT_WAREHOUSE_BACKEND"

#: Decompressed Parquet, indexes and scratch space during a scan cost more than
#: the archive itself. Planning against the raw number is how a disk fills up.
WORKING_SET_MULTIPLIER = 1.5

#: Free space to leave behind. macOS starts misbehaving well before 0 bytes.
DEFAULT_HEADROOM_GB = 25.0

GB = 1024.0**3


@dataclass(frozen=True)
class Backend:
    key: str
    title: str
    status: str  # always "not_configured" in this build
    when: str
    cost: str
    caveat: str

    def as_dict(self) -> dict[str, object]:
        return {
            "backend": self.key,
            "title": self.title,
            "status": self.status,
            "when_to_use": self.when,
            "rough_cost": self.cost,
            "caveat": self.caveat,
        }


#: Ordered by what to reach for first, not by capability.
BACKENDS: tuple[Backend, ...] = (
    Backend(
        key="s3_parquet_duckdb",
        title="S3/R2 Parquet queried in place with DuckDB",
        status="not_configured",
        when=(
            "Default answer for a 300 GB archive. Partition by day and mint, then read only the "
            "partitions an event touches. A 100-event study reads a few GB, not 300."
        ),
        cost="~$7/TB-month storage, plus egress only on what you scan",
        caveat="Needs the dump to be Parquet and partitioned; a 300 GB CSV tarball must be converted first.",
    ),
    Backend(
        key="external_ssd",
        title="External NVMe SSD, mounted locally",
        status="not_configured",
        when=(
            "You want repeated full scans offline and on one machine. Simplest possible option: "
            "no network, no service, no bill."
        ),
        cost="~$80-150 one-off for 1-2 TB",
        caveat="USB enclosures throttle when hot; a full scan is disk-bound, not CPU-bound.",
    ),
    Backend(
        key="vps",
        title="VPS with attached block storage",
        status="not_configured",
        when="The dump lives near where it was published and the laptop only pulls aggregates back.",
        cost="~$20-60/month for 8 vCPU and 500 GB",
        caveat="Now you are running a machine. Snapshot it or accept re-downloading after any wipe.",
    ),
    Backend(
        key="postgres",
        title="Postgres with a partitioned trades table",
        status="not_configured",
        when="You want indexed point lookups (one mint, one hour) far more than full scans.",
        cost="Managed: ~$50+/month at this size",
        caveat="Loading 300 GB into Postgres is slow and roughly doubles on disk with indexes.",
    ),
    Backend(
        key="clickhouse",
        title="ClickHouse",
        status="not_configured",
        when="Repeated heavy aggregate scans over the whole corpus, daily rather than occasionally.",
        cost="Self-hosted on the VPS above, or managed from ~$100/month",
        caveat="Fastest option and the most operational overhead. Overkill for a one-off 100-event study.",
    ),
    Backend(
        key="local_disk",
        title="This machine's internal disk",
        status="not_configured",
        when="Only when the working set genuinely fits with headroom — see the `disk` block below.",
        cost="free",
        caveat="A full disk on macOS is not a graceful failure mode.",
    ),
)

BACKENDS_BY_KEY = {b.key: b for b in BACKENDS}


def disk_report(path: Path | str = ".") -> dict[str, object]:
    """Free/total space for the volume holding `path`. Read-only."""
    usage = shutil.disk_usage(Path(path).resolve())
    return {
        "path": str(Path(path).resolve()),
        "total_gb": round(usage.total / GB, 1),
        "used_gb": round(usage.used / GB, 1),
        "free_gb": round(usage.free / GB, 1),
        "used_pct": round(100.0 * usage.used / usage.total, 1) if usage.total else 0.0,
    }


def configured_backend() -> dict[str, object]:
    """Which backend a future ingestion change would target, by name only."""
    raw = (os.environ.get(BACKEND_ENV) or "").strip()
    if not raw:
        return {"env": BACKEND_ENV, "set": False, "backend": None, "status": "not_configured"}
    # Never echo an unrecognised value: this command must not become a way to
    # print arbitrary environment contents.
    known = raw in BACKENDS_BY_KEY
    return {
        "env": BACKEND_ENV,
        "set": True,
        "backend": raw if known else "<unrecognised>",
        "status": "not_configured",
        "note": (
            "recognised name; no ingestion backend is implemented in this build"
            if known
            else f"value is not one of {sorted(BACKENDS_BY_KEY)}"
        ),
    }


def plan(
    dataset_gb: float,
    *,
    path: Path | str = ".",
    headroom_gb: float = DEFAULT_HEADROOM_GB,
    multiplier: float = WORKING_SET_MULTIPLIER,
) -> dict[str, object]:
    """Answer "can this dataset live here, and if not, where?" — nothing else.

    Downloads nothing, creates nothing, and contacts nobody.
    """
    disk = disk_report(path)
    free_gb = float(disk["free_gb"])
    working_gb = round(dataset_gb * multiplier, 1)
    required_gb = round(working_gb + headroom_gb, 1)
    fits = free_gb >= required_gb

    if fits:
        recommended = ["local_disk", "s3_parquet_duckdb"]
        verdict = (
            f"{working_gb} GB working set plus {headroom_gb} GB headroom fits in {free_gb} GB free — "
            "local is viable, but partitioned Parquet still scans far less."
        )
    else:
        recommended = ["s3_parquet_duckdb", "external_ssd", "vps", "clickhouse"]
        verdict = (
            f"DO NOT download locally: needs ~{required_gb} GB "
            f"({dataset_gb} GB raw x{multiplier} working set + {headroom_gb} GB headroom) "
            f"but only {free_gb} GB is free — short by {round(required_gb - free_gb, 1)} GB."
        )

    return {
        "action": "plan_only",
        "ingestion": "not implemented; this command downloads nothing",
        "dataset_gb": dataset_gb,
        "working_set_gb": working_gb,
        "required_gb": required_gb,
        "fits_locally": fits,
        "verdict": verdict,
        "disk": disk,
        "configured": configured_backend(),
        "recommended": recommended,
        "backends": [BACKENDS_BY_KEY[k].as_dict() for k in recommended],
        "docs": "docs/heavy-data.md",
    }


def status(path: Path | str = ".") -> dict[str, object]:
    """Current warehouse configuration and disk headroom. Always inert."""
    return {
        "configured": configured_backend(),
        "disk": disk_report(path),
        "backends": [b.as_dict() for b in BACKENDS],
        "ingestion_supported": False,
        "docs": "docs/heavy-data.md",
    }
