"""Offline validation for hand-curated real event seeds."""

from __future__ import annotations

from pathlib import Path

import pytest

from khunt.pipeline.seed import validate_seed

VALID_MINT = "So11111111111111111111111111111111111111112"
OTHER_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def write_yaml(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "events.yaml"
    path.write_text(body, encoding="utf8")
    return path


def test_seed_template_validates_with_expected_warnings() -> None:
    report, specs = validate_seed(Path("templates/events.seed.yaml"))

    assert report.ok
    assert len(specs) == 3
    assert [i.level for i in report.warnings] == ["warning", "warning"]
    assert "below the 20" in report.warnings[-1].message


def test_seed_requires_timezone_explicit_timestamp(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        f"""
version: 1
events:
  - id: evt_001
    mint: {VALID_MINT}
    mention_ts: '2026-07-14T18:32:00'
""",
    )

    report, specs = validate_seed(path)

    assert not report.ok
    assert specs == []
    assert any(i.field == "mention_ts" and "no UTC offset" in i.message for i in report.errors)


def test_seed_rejects_invalid_mint(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        """
version: 1
events:
  - id: evt_001
    mint: not-a-solana-address
    mention_ts: '2026-07-14T18:32:00Z'
""",
    )

    report, specs = validate_seed(path)

    assert not report.ok
    assert specs == []
    assert any(i.field == "mint" and "Solana address" in i.message for i in report.errors)


def test_seed_rejects_duplicate_id(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        f"""
version: 1
events:
  - id: evt_dup
    mint: {VALID_MINT}
    mention_ts: '2026-07-14T18:32:00Z'
  - id: evt_dup
    mint: {OTHER_MINT}
    mention_ts: '2026-07-15T18:32:00Z'
""",
    )

    report, specs = validate_seed(path)

    assert not report.ok
    assert len(specs) == 1
    assert any(i.field == "id" and "duplicate id" in i.message for i in report.errors)


def test_seed_rejects_duplicate_mint_and_anchor(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        f"""
version: 1
events:
  - id: evt_001
    mint: {VALID_MINT}
    mention_ts: '2026-07-14T18:32:00Z'
  - id: evt_002
    mint: {VALID_MINT}
    mention_ts: '2026-07-14T18:32:00Z'
""",
    )

    report, specs = validate_seed(path)

    assert not report.ok
    assert len(specs) == 1
    assert any("same mint and anchor" in i.message for i in report.errors)


def test_seed_csv_rejects_unknown_columns(tmp_path: Path) -> None:
    path = tmp_path / "events.csv"
    path.write_text(
        "id,mint,mention_time,mention_ts\n"
        f"evt_001,{VALID_MINT},bad,2026-07-14T18:32:00Z\n",
        encoding="utf8",
    )

    report, _ = validate_seed(path)

    assert not report.ok
    assert any("unknown CSV column" in i.message for i in report.errors)


def test_seed_missing_file_raises_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        validate_seed(tmp_path / "missing.yaml")
