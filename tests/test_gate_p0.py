"""Gate 0 — setup and project contract (PLAN.md P0.10).

Checks that the environment, config, raw manifest, interim parquet and logs are
all present and consistent. These tests must pass before Phase 1 starts.
"""

from __future__ import annotations

import csv
import hashlib
import random
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
import yaml

from shopsphere.logging_utils import (
    append_data_quality_entry,
    append_progress_line,
    check_row_count,
    set_seed,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "outputs" / "audit" / "raw_file_manifest.csv"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"
DQ_LOG = ROOT / "outputs" / "logs" / "data_quality_log.md"
PROGRESS_LOG = ROOT / "outputs" / "logs" / "progress_log.md"

REQUIRED_KEYS = {
    "project",
    "seed",
    "timezone",
    "splits",
    "channels",
    "budget",
    "metrics",
    "tables",
    "expected_raw_shapes",
    "paths",
}


@pytest.fixture(scope="module")
def settings() -> dict:
    with (ROOT / "config" / "settings.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def test_settings_has_required_keys(settings: dict) -> None:
    assert REQUIRED_KEYS <= set(settings)


def test_seed_and_split_contract(settings: dict) -> None:
    assert settings["seed"] == 42

    train = settings["splits"]["train"]
    validation = settings["splits"]["validation"]
    test = settings["splits"]["test"]
    assert train["end"] < validation["start"]
    assert validation["end"] < test["start"]
    assert str(test["end"]) == "2026-06-30"


def test_channels_and_budget_constraints(settings: dict) -> None:
    paid = settings["channels"]["paid"]
    assert paid == ["Paid Search", "Paid Social", "Display", "Email", "Affiliate"]
    assert settings["channels"]["non_paid"] == ["Organic", "Direct"]

    budget = settings["budget"]
    assert budget["band"] == 0.30
    assert budget["floor"] == 0.08
    assert budget["window_days"] == 90


# ---------------------------------------------------------------------------
# Raw manifest
# ---------------------------------------------------------------------------
def test_manifest_exists_and_is_complete() -> None:
    assert MANIFEST.exists(), "run scripts/build_raw_manifest.py"
    with MANIFEST.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 4
    for row in rows:
        assert row["detected_format"] == "xlsx"
        assert row["sheet_name"] == "in"
        assert len(row["sha256"]) == 64
        assert int(row["size_bytes"]) > 0
        assert int(row["rows"]) > 0
        assert int(row["columns"]) > 0


def test_manifest_hashes_match_raw_files() -> None:
    with MANIFEST.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    for row in rows:
        path = ROOT / row["relative_path"]
        assert path.exists(), f"raw file missing: {path}"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == row["sha256"], f"hash changed: {path.name}"


# ---------------------------------------------------------------------------
# Interim parquet
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("table", "expected_rows", "expected_cols"),
    [
        ("customer", 75150, 25),
        ("touchpoint", 372960, 27),
        ("campaign_daily", 17205, 23),
        ("channel_region_daily", 30660, 23),
    ],
)
def test_interim_shapes(
    table: str, expected_rows: int, expected_cols: int, settings: dict
) -> None:
    path = ROOT / settings["paths"]["interim"] / f"raw_{table}.parquet"
    assert path.exists(), f"run `uv run python -m shopsphere.io` first: {path}"
    metadata = pq.ParquetFile(path).metadata
    assert metadata.num_rows == expected_rows
    assert metadata.num_columns == expected_cols


def test_interim_keeps_text_as_text(settings: dict) -> None:
    path = ROOT / settings["paths"]["interim"] / "raw_touchpoint.parquet"
    frame = pd.read_parquet(path, columns=["event_timestamp"])
    assert pd.api.types.is_string_dtype(frame["event_timestamp"])
    assert frame["event_timestamp"].isna().sum() == 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def test_set_seed_is_reproducible() -> None:
    set_seed(42)
    first = (random.random(), float(np.random.rand()))
    set_seed(42)
    second = (random.random(), float(np.random.rand()))
    assert first == second


def test_row_count_helper_records_and_asserts(tmp_path: Path) -> None:
    record = tmp_path / "row_counts.csv"
    check = check_row_count(
        step="dedupe",
        table="touchpoint",
        rows_before=372_960,
        rows_after=372_260,
        expected_delta=-700,
        record_path=record,
    )
    assert check.status == "PASS"
    assert record.exists()

    with pytest.raises(AssertionError):
        check_row_count(
            step="dedupe",
            table="touchpoint",
            rows_before=10,
            rows_after=9,
            expected_delta=0,
            record_path=record,
        )


def test_data_quality_entry_rejects_duplicate_id(tmp_path: Path) -> None:
    log = tmp_path / "dq.md"
    kwargs = dict(
        dq_id="DQ-999",
        phase=0,
        table="test",
        kind="ASSUMPTION",
        what="test entry",
        rows_affected="0",
        why="unit test",
        impact="none",
        evidence="tests/test_gate_p0.py",
    )
    append_data_quality_entry(log_path=log, **kwargs)
    with pytest.raises(ValueError):
        append_data_quality_entry(log_path=log, **kwargs)


def test_progress_line_format(tmp_path: Path) -> None:
    log = tmp_path / "progress.md"
    append_progress_line(
        phase_item="P0.10",
        status="done",
        evidence="tests/test_gate_p0.py",
        note="unit test",
        log_path=log,
    )
    line = log.read_text(encoding="utf-8").strip()
    assert line.startswith("20")
    assert " | P0.10 | done | evidence: tests/test_gate_p0.py | unit test" in line


# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------
def test_logs_are_initialised() -> None:
    assert DQ_LOG.exists() and "DQ-001" in DQ_LOG.read_text(encoding="utf-8")
    assert PROGRESS_LOG.exists() and "P0.05" in PROGRESS_LOG.read_text(encoding="utf-8")

    assert LEDGER.exists()
    header = LEDGER.read_text(encoding="utf-8").splitlines()[0]
    assert header == "number_id,value,unit,description,source_file,phase,date"
