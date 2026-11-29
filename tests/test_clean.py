"""Unit tests for the Phase 2 cleaning primitives (P2.01–P2.04).

These are unit tests, not the Gate 2 suite: they cover the mapping loader, the
strict mapper and the dedupe primitives, plus the row counts of the tables built
so far.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from shopsphere.clean import (
    apply_mapping,
    dedupe_campaign_day,
    dedupe_touchpoint,
    differing_columns_within_groups,
    keep_latest,
    load_mapping,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


# ---------------------------------------------------------------------------
# P2.01 — mappings
# ---------------------------------------------------------------------------
def test_gender_map_has_sixteen_spellings_and_four_categories() -> None:
    mapping = load_mapping("gender")
    assert len(mapping) == 16
    assert set(mapping.values()) == {"Male", "Female", "Non-binary", "Prefer not to say"}


def test_region_map_has_twenty_four_spellings_and_six_regions() -> None:
    mapping = load_mapping("region")
    assert len(mapping) == 24
    assert set(mapping.values()) == {
        "Central",
        "East",
        "North",
        "North-East",
        "South",
        "West",
    }


def test_region_map_strips_nothing_silently() -> None:
    """Whitespace variants are explicit entries, not handled by a strip()."""
    mapping = load_mapping("region")
    assert "North " in mapping
    assert "North" in mapping
    assert mapping["North "] == mapping["North"] == "North"


def test_apply_mapping_raises_on_unknown_value() -> None:
    mapping = load_mapping("gender")
    with pytest.raises(ValueError, match="no mapping"):
        apply_mapping(pd.Series(["Female", "Alien"]), mapping, column="test")


def test_apply_mapping_is_exact_not_fuzzy() -> None:
    """A plausible-looking variant we never mapped must fail, not be accepted."""
    mapping = load_mapping("region")
    with pytest.raises(ValueError, match="no mapping"):
        apply_mapping(pd.Series(["North East"]), mapping, column="test")


def test_apply_mapping_preserves_nulls() -> None:
    mapping = load_mapping("gender")
    out = apply_mapping(pd.Series(["Male", None]), mapping, column="test")
    assert out.iloc[0] == "Male"
    assert pd.isna(out.iloc[1])


# ---------------------------------------------------------------------------
# Dedupe primitives
# ---------------------------------------------------------------------------
def test_keep_latest_keeps_maximum_timestamp() -> None:
    frame = pd.DataFrame(
        {
            "k": ["a", "a", "b"],
            "ts": [
                "2026-01-02T00:00:00Z",
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
            ],
            "value": [2, 1, 3],
        }
    )
    kept, dropped = keep_latest(frame, ["k"], "ts")

    assert len(kept) == 2
    assert len(dropped) == 1
    assert kept.loc[kept["k"] == "a", "value"].iloc[0] == 2  # later timestamp wins
    assert dropped["value"].tolist() == [1]


def test_keep_latest_rejects_unparseable_timestamps() -> None:
    frame = pd.DataFrame({"k": ["a"], "ts": ["not a date"]})
    with pytest.raises(ValueError, match="unparseable"):
        keep_latest(frame, ["k"], "ts")


def test_dedupe_touchpoint_raises_when_other_columns_differ() -> None:
    frame = pd.DataFrame(
        {
            "touchpoint_id": ["t1", "t1"],
            "ingestion_ts_utc": ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"],
            "order_value_inr": [100.0, 250.0],  # a real difference: must not be discarded
        }
    )
    with pytest.raises(ValueError, match="differ in columns other than"):
        dedupe_touchpoint(frame)


def test_dedupe_campaign_day_raises_when_metrics_differ() -> None:
    frame = pd.DataFrame(
        {
            "performance_date": ["2026-01-01", "2026-01-01"],
            "campaign_id": ["c1", "c1"],
            "record_loaded_ts_utc": ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"],
            "actual_spend_inr": [10.0, 99.0],
        }
    )
    with pytest.raises(ValueError, match="differ in columns other than"):
        dedupe_campaign_day(frame)


def test_differing_columns_ignores_the_lineage_column() -> None:
    frame = pd.DataFrame(
        {
            "id": ["a", "a"],
            "loaded": ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"],
            "metric": [1, 1],
        }
    )
    assert differing_columns_within_groups(frame, ["id"], ignore=["loaded"]) == {}


# ---------------------------------------------------------------------------
# Tables built in this batch
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "expected_rows"),
    [
        ("customer_dim", 75_000),
        ("customer_history", 150),
        ("touchpoint", 372_260),
        ("campaign_day", 17_125),
    ],
)
def test_clean_table_row_counts(name: str, expected_rows: int) -> None:
    path = CLEAN / f"{name}.parquet"
    assert path.exists(), f"run the Phase 2 notebook: {path}"
    assert len(pd.read_parquet(path)) == expected_rows


def test_customer_dim_is_one_row_per_customer() -> None:
    dim = pd.read_parquet(CLEAN / "customer_dim.parquet", columns=["customer_id"])
    assert dim["customer_id"].is_unique
    assert len(dim) == 75_000


def test_customer_dim_has_canonical_categories_only() -> None:
    dim = pd.read_parquet(
        CLEAN / "customer_dim.parquet", columns=["gender", "region", "gender_raw", "region_raw"]
    )
    assert set(dim["gender"].unique()) == {"Male", "Female", "Non-binary", "Prefer not to say"}
    assert set(dim["region"].unique()) == {
        "Central",
        "East",
        "North",
        "North-East",
        "South",
        "West",
    }
    # raw labels are retained for auditability
    assert dim["gender_raw"].nunique() == 16
    assert dim["region_raw"].nunique() == 24


def test_touchpoint_and_campaign_day_keys_are_unique() -> None:
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet", columns=["touchpoint_id"])
    campaign = pd.read_parquet(
        CLEAN / "campaign_day.parquet", columns=["performance_date", "campaign_id"]
    )
    assert touchpoint["touchpoint_id"].is_unique
    assert not campaign.duplicated(["performance_date", "campaign_id"]).any()


def test_dedupe_removed_exactly_the_documented_rows() -> None:
    counts = pd.read_csv(ROOT / "outputs" / "audit" / "dedupe_counts.csv")
    removed = dict(zip(counts["table"], counts["rows_removed"]))
    assert removed["customer_dim"] == 150
    assert removed["touchpoint"] == 700
    assert removed["campaign_day"] == 80
