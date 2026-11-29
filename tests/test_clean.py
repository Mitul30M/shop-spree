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


# ---------------------------------------------------------------------------
# P2.05 — channel-region-day
# ---------------------------------------------------------------------------
def test_channel_region_key_is_unique_after_normalisation() -> None:
    frame = pd.read_parquet(CLEAN / "channel_region_daily.parquet")
    assert len(frame) == 30_660
    assert not frame.duplicated(["performance_date", "channel", "region"]).any()
    assert set(frame["region"].unique()) == {
        "Central", "East", "North", "North-East", "South", "West"
    }


def test_channel_region_missing_spend_is_flagged_not_filled() -> None:
    frame = pd.read_parquet(CLEAN / "channel_region_daily.parquet")

    nulls = int(frame["spend_inr"].isna().sum())
    assert nulls == 92
    assert int(frame["is_spend_missing"].sum()) == nulls
    assert frame.loc[frame["is_spend_missing"], "spend_inr"].isna().all()
    assert not (frame.loc[frame["is_spend_missing"], "spend_inr"] == 0).any()


# ---------------------------------------------------------------------------
# P2.06 — event time columns and the business-date basis
# ---------------------------------------------------------------------------
def test_event_time_columns_exist_and_are_populated() -> None:
    frame = pd.read_parquet(
        CLEAN / "touchpoint.parquet",
        columns=["event_ts_utc", "event_ts_ist", "event_date_utc", "event_date_ist", "business_date"],
    )
    assert len(frame) == 372_260
    for column in frame.columns:
        assert frame[column].isna().sum() == 0, f"{column} has nulls"


def test_business_date_is_the_utc_date() -> None:
    frame = pd.read_parquet(
        CLEAN / "touchpoint.parquet", columns=["event_date_utc", "business_date"]
    )
    assert (frame["business_date"] == frame["event_date_utc"]).all()
    assert frame["business_date"].min() == pd.Timestamp("2024-07-01")
    assert frame["business_date"].max() == pd.Timestamp("2026-06-30")


def test_purchases_reconcile_exactly_on_utc_and_not_on_ist() -> None:
    rec = pd.read_csv(ROOT / "outputs" / "audit" / "business_date_reconciliation.csv")
    orders = rec[rec["test"] == "purchases vs total_orders"].set_index("basis")

    assert orders.loc["UTC", "exact_pairs"] == orders.loc["UTC", "pairs"] == 30_660
    assert orders.loc["UTC", "abs_difference"] == 0
    assert abs(orders.loc["UTC", "correlation"] - 1.0) < 1e-9

    assert orders.loc["IST", "abs_difference"] > 0
    assert orders.loc["IST", "exact_pairs"] < orders.loc["UTC", "exact_pairs"]


def test_settings_declare_the_utc_business_date() -> None:
    import yaml

    settings = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert settings["timezone"]["business"] == "UTC"
    assert settings["timezone"]["decision"] == "DQ-014"


# ---------------------------------------------------------------------------
# P2.07 — age_clean
# ---------------------------------------------------------------------------
def test_age_clean_nulls_missing_and_out_of_range_only() -> None:
    frame = pd.read_parquet(CLEAN / "customer_dim.parquet", columns=["age", "age_clean"])

    observed = frame["age"]
    out_of_range = observed.notna() & ~observed.between(18, 80)
    expected_nulls = int(observed.isna().sum()) + int(out_of_range.sum())

    assert int(frame["age_clean"].isna().sum()) == expected_nulls
    assert frame.loc[observed.between(18, 80), "age_clean"].notna().all()
    # the source column is untouched
    assert int(observed.isna().sum()) == 896
    assert int(out_of_range.sum()) == 160


def test_no_customer_is_dropped_by_age_cleaning() -> None:
    dim = pd.read_parquet(CLEAN / "customer_dim.parquet", columns=["customer_id"])
    assert len(dim) == 75_000


# ---------------------------------------------------------------------------
# P2.08 — missingness policy
# ---------------------------------------------------------------------------
def test_every_null_column_has_a_policy() -> None:
    policy = pd.read_csv(ROOT / "outputs" / "tables" / "missingness_policy.csv")
    assert set(policy["classification"]) <= {"structural", "error", "fill"}

    tables = {
        name: pd.read_parquet(CLEAN / f"{name}.parquet")
        for name in [
            "customer_dim",
            "customer_history",
            "touchpoint",
            "campaign_day",
            "channel_region_daily",
            "journey",
            "order",
            "session",
            "calendar",
        ]
    }
    recorded = set(zip(policy["table"], policy["column"]))
    actual = {
        (name, column)
        for name, frame in tables.items()
        for column in frame.columns
        if frame[column].isna().any()
    }
    assert actual == recorded, f"unclassified: {sorted(actual - recorded)}"


def test_no_null_column_is_marked_for_fill() -> None:
    policy = pd.read_csv(ROOT / "outputs" / "tables" / "missingness_policy.csv")
    assert (policy["classification"] == "fill").sum() == 0


def test_outcome_fields_are_never_marked_for_fill() -> None:
    policy = pd.read_csv(ROOT / "outputs" / "tables" / "missingness_policy.csv")
    outcome_columns = {
        "order_value_inr",
        "discount_value_inr",
        "contribution_margin_inr",
        "returned_within_30d",
        "order_id",
    }
    selected = policy[policy["column"].isin(outcome_columns)]
    assert len(selected) == 5
    assert (selected["classification"] == "structural").all()


def test_error_classified_gaps_carry_a_flag_column() -> None:
    policy = pd.read_csv(ROOT / "outputs" / "tables" / "missingness_policy.csv")
    errors = policy[policy["classification"] == "error"]
    assert set(errors["column"]) == {
        "actual_spend_inr", "attributed_revenue_7d_inr", "spend_inr"
    }
    assert errors["action"].str.contains("flagged").all()


# ---------------------------------------------------------------------------
# P2.09 — journey grain
# ---------------------------------------------------------------------------
def test_journey_table_is_one_row_per_journey() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet")
    assert len(journeys) == 120_000
    assert journeys["journey_id"].is_unique
    assert set(journeys["n_orders"].unique()) <= {0, 1}


def test_journey_money_is_conserved_with_the_order_table() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["total_order_value_inr", "n_orders"])
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["order_value_inr"])

    assert int(journeys["n_orders"].sum()) == len(orders)
    assert abs(journeys["total_order_value_inr"].sum() - orders["order_value_inr"].sum()) < 0.01


def test_journey_attributes_are_constant_by_construction() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet")
    for column in ["region", "device_type", "platform", "experiment_group", "first_touch_channel"]:
        assert journeys[column].notna().all(), f"{column} has nulls at journey grain"
    assert set(journeys["converted_within_7d"].unique()) <= {0, 1}


def test_journey_payment_failure_reads_checkout_events_not_purchases() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["any_payment_failure"])
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet", columns=["payment_failure_flag", "event_type"])

    flagged = int(touchpoint["payment_failure_flag"].sum())
    assert flagged == 3_030
    assert int(journeys["any_payment_failure"].sum()) == flagged


# ---------------------------------------------------------------------------
# P2.10 — order grain
# ---------------------------------------------------------------------------
def test_order_table_is_one_row_per_order() -> None:
    orders = pd.read_parquet(CLEAN / "order.parquet")
    assert len(orders) == 20_343
    assert orders["order_id"].is_unique
    assert orders["journey_id"].notna().all()


def test_no_journey_has_two_orders_after_dedupe() -> None:
    """The Phase 1 '37 two-purchase journeys' were duplicate rows (DQ-017)."""
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["orders_in_journey", "is_multi_order_journey"])
    assert (orders["orders_in_journey"] == 1).all()
    assert int(orders["is_multi_order_journey"].sum()) == 0


def test_order_table_has_no_payment_failure_column() -> None:
    """The flag lives on checkout_start events, so it is not an order attribute."""
    orders = pd.read_parquet(CLEAN / "order.parquet")
    assert "payment_failure_flag" not in orders.columns


# ---------------------------------------------------------------------------
# P2.11 — session grain
# ---------------------------------------------------------------------------
def test_session_table_is_one_row_per_session() -> None:
    sessions = pd.read_parquet(CLEAN / "session.parquet")
    assert len(sessions) == 140_552
    assert sessions["session_id"].is_unique


def test_session_funnel_is_monotone() -> None:
    sessions = pd.read_parquet(CLEAN / "session.parquet")
    steps = [
        int(sessions["has_product_view"].sum()),
        int(sessions["has_add_to_cart"].sum()),
        int(sessions["has_checkout_start"].sum()),
        int(sessions["has_purchase"].sum()),
    ]
    assert steps == sorted(steps, reverse=True)
    assert steps[-1] == 20_343


def test_session_order_value_sums_to_the_order_total() -> None:
    sessions = pd.read_parquet(CLEAN / "session.parquet", columns=["total_order_value_inr"])
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["order_value_inr"])
    assert abs(sessions["total_order_value_inr"].sum() - orders["order_value_inr"].sum()) < 0.01


# ---------------------------------------------------------------------------
# P2.12 — calendar
# ---------------------------------------------------------------------------
def test_calendar_has_one_row_per_date() -> None:
    calendar = pd.read_parquet(CLEAN / "calendar.parquet")
    assert len(calendar) == 730
    assert calendar["date"].is_unique
    assert calendar["date"].min() == pd.Timestamp("2024-07-01")
    assert calendar["date"].max() == pd.Timestamp("2026-06-30")


def test_festival_flag_is_identical_to_the_festival_surge_scenario() -> None:
    """They are perfectly confounded; no analysis may separate them (DQ-018)."""
    calendar = pd.read_parquet(CLEAN / "calendar.parquet")
    festival = set(calendar.loc[calendar["festival_period_flag"] == 1, "date"])
    surge = set(calendar.loc[calendar["budget_scenario"] == "Festival Surge", "date"])

    assert len(festival) == 104
    assert festival == surge


def test_calendar_scenarios_cover_every_date_exactly_once() -> None:
    calendar = pd.read_parquet(CLEAN / "calendar.parquet")
    counts = calendar["budget_scenario"].value_counts().to_dict()
    assert counts == {"Baseline": 508, "Constrained": 118, "Festival Surge": 104}
    assert set(calendar["scenario_interpretation"]) == {"baseline", "conservative", "festival surge"}


def test_weather_is_stored_as_a_cell_level_aggregate() -> None:
    calendar = pd.read_parquet(CLEAN / "calendar.parquet")
    assert calendar["n_weather_disrupted_cells"].between(0, 42).all()
    assert int(calendar["any_weather_disruption"].sum()) == 239
    assert (calendar["n_channel_region_cells"] == 42).all()
