"""Heavy dataset planning stays inert and honest about disk headroom."""

from __future__ import annotations

from khunt import warehouse


def test_warehouse_plan_rejects_too_small_local_disk(monkeypatch, tmp_path) -> None:
    class FakeUsage:
        total = 500 * warehouse.GB
        used = 470 * warehouse.GB
        free = 30 * warehouse.GB

    monkeypatch.setattr(warehouse.shutil, "disk_usage", lambda _path: FakeUsage())

    result = warehouse.plan(300, path=tmp_path)

    assert result["action"] == "plan_only"
    assert result["ingestion"] == "not implemented; this command downloads nothing"
    assert result["fits_locally"] is False
    assert result["required_gb"] == 475.0
    assert "DO NOT download locally" in result["verdict"]
    assert result["recommended"][0] == "s3_parquet_duckdb"


def test_warehouse_plan_allows_local_when_working_set_fits(monkeypatch, tmp_path) -> None:
    class FakeUsage:
        total = 1000 * warehouse.GB
        used = 300 * warehouse.GB
        free = 700 * warehouse.GB

    monkeypatch.setattr(warehouse.shutil, "disk_usage", lambda _path: FakeUsage())

    result = warehouse.plan(300, path=tmp_path)

    assert result["fits_locally"] is True
    assert result["recommended"][:2] == ["local_disk", "s3_parquet_duckdb"]


def test_warehouse_status_does_not_echo_unknown_env_value(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(warehouse.BACKEND_ENV, "secret-looking-dsn://token@example")

    result = warehouse.status(tmp_path)

    assert result["ingestion_supported"] is False
    assert result["configured"]["backend"] == "<unrecognised>"
    assert "secret-looking" not in str(result)


def test_warehouse_status_recognises_backend_name_only(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(warehouse.BACKEND_ENV, "external_ssd")

    result = warehouse.status(tmp_path)

    assert result["configured"]["backend"] == "external_ssd"
    assert result["configured"]["status"] == "not_configured"
