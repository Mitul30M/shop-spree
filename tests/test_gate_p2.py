"""Gate 2 — cleaning and the relational model (PLAN.md P2.16).

Gate 2 requires: every clean table exists with its grain asserted, the row
reconciliation has no unexplained rows, the data-quality log lists every material
change, and these tests pass. The tests check the *invariants*, not just the file list:
key uniqueness, category closure, conservation of money, and that nothing was silently
filled.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
AUDIT = ROOT / "outputs" / "audit"
TABLES = ROOT / "outputs" / "tables"
DQ_LOG = ROOT / "outputs" / "logs" / "data_quality_log.md"

EXPECTED_ROWS = {
    "customer_dim": 75_000,
    "customer_history": 150,
    "touchpoint": 372_260,
    "campaign_day": 17_125,
    "channel_region_daily": 30_660,
    "journey": 120_000,
    "order": 20_343,
    "session": 140_552,
    "calendar": 730,
}

KEY_COLUMNS = {
    "customer_dim": ["customer_id"],
    "customer_history": ["customer_id", "record_updated_ts_utc"],
    "touchpoint": ["touchpoint_id"],
    "campaign_day": ["performance_date", "campaign_id"],
    "channel_region_daily": ["performance_date", "channel", "region"],
    "journey": ["journey_id"],
    "order": ["order_id"],
    "session": ["session_id"],
    "calendar": ["date"],
}

CANONICAL_GENDER = {"Male", "Female", "Non-binary", "Prefer not to say"}
CANONICAL_REGION = {"Central", "East", "North", "North-East", "South", "West"}


# ---------------------------------------------------------------------------
# Tables exist at their declared grain
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(("table", "expected"), sorted(EXPECTED_ROWS.items()))
def test_clean_table_has_expected_row_count(table: str, expected: int) -> None:
    path = CLEAN / f"{table}.parquet"
    assert path.exists(), f"run the Phase 2 notebook: {path}"
    assert len(pd.read_parquet(path)) == expected


@pytest.mark.parametrize(("table", "keys"), sorted(KEY_COLUMNS.items()))
def test_clean_table_key_is_unique(table: str, keys: list[str]) -> None:
    frame = pd.read_parquet(CLEAN / f"{table}.parquet", columns=keys)
    assert not frame.duplicated(keys).any(), f"{table} key {keys} is not unique"
    assert frame[keys].notna().all().all(), f"{table} key {keys} contains nulls"


# ---------------------------------------------------------------------------
# No unmapped categories
# ---------------------------------------------------------------------------
def test_gender_and_region_are_canonical_everywhere() -> None:
    dim = pd.read_parquet(CLEAN / "customer_dim.parquet", columns=["gender", "region"])
    history = pd.read_parquet(CLEAN / "customer_history.parquet", columns=["gender", "region"])
    channel_region = pd.read_parquet(CLEAN / "channel_region_daily.parquet", columns=["region"])
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["region"])
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["region"])
    sessions = pd.read_parquet(CLEAN / "session.parquet", columns=["region"])

    for frame in (dim, history):
        assert set(frame["gender"].unique()) == CANONICAL_GENDER
        assert set(frame["region"].unique()) == CANONICAL_REGION
    for frame in (channel_region, journeys, orders, sessions):
        assert set(frame["region"].unique()) == CANONICAL_REGION


def test_mapping_files_cover_every_raw_value() -> None:
    mappings = pd.read_csv(AUDIT / "mapping_application.csv")
    assert len(mappings) == 3
    assert (mappings["unmapped_distinct"] == 0).all()
    assert (mappings["status"] == "PASS").all()
    assert mappings["canonical_distinct"].tolist() == [4, 6, 6]


# ---------------------------------------------------------------------------
# Nothing was zero-filled
# ---------------------------------------------------------------------------
def test_spend_nulls_are_preserved_and_flagged() -> None:
    frame = pd.read_parquet(CLEAN / "channel_region_daily.parquet")

    nulls = int(frame["spend_inr"].isna().sum())
    assert nulls == 92
    assert int(frame["is_spend_missing"].sum()) == nulls
    assert frame.loc[frame["is_spend_missing"], "spend_inr"].isna().all()
    # A zero here would be a fabricated value, not a real one.
    assert not (frame.loc[frame["is_spend_missing"], "spend_inr"] == 0).any()


def test_campaign_spend_and_revenue_gaps_are_flagged_not_filled() -> None:
    frame = pd.read_parquet(CLEAN / "campaign_day.parquet")

    assert int(frame["actual_spend_inr"].isna().sum()) == int(frame["is_actual_spend_missing"].sum())
    assert int(frame["attributed_revenue_7d_inr"].isna().sum()) == int(
        frame["is_attributed_revenue_missing"].sum()
    )
    assert not (frame.loc[frame["is_actual_spend_missing"], "actual_spend_inr"] == 0).any()


def test_outcome_fields_are_never_filled() -> None:
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet")
    purchase_only = [
        "order_id",
        "order_value_inr",
        "discount_value_inr",
        "contribution_margin_inr",
        "returned_within_30d",
    ]
    non_purchase = touchpoint[touchpoint["event_type"] != "purchase"]
    assert non_purchase[purchase_only].isna().all().all()


# ---------------------------------------------------------------------------
# Order count and the dedupe correction
# ---------------------------------------------------------------------------
def test_order_count_is_exactly_the_platform_total() -> None:
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["order_id"])
    channel_region = pd.read_parquet(CLEAN / "channel_region_daily.parquet", columns=["total_orders"])

    assert len(orders) == 20_343
    assert int(channel_region["total_orders"].sum()) == 20_343


def test_no_journey_has_two_orders() -> None:
    """The Phase 1 '37 two-purchase journeys' were duplicate rows (DQ-017)."""
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["orders_in_journey", "is_multi_order_journey"])
    assert (orders["orders_in_journey"] == 1).all()
    assert int(orders["is_multi_order_journey"].sum()) == 0


# ---------------------------------------------------------------------------
# Money and outcomes are conserved across grains
# ---------------------------------------------------------------------------
def test_money_is_conserved_across_journey_order_and_session() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["total_order_value_inr"])
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["order_value_inr"])
    sessions = pd.read_parquet(CLEAN / "session.parquet", columns=["total_order_value_inr"])

    total = orders["order_value_inr"].sum()
    assert abs(journeys["total_order_value_inr"].sum() - total) < 0.01
    assert abs(sessions["total_order_value_inr"].sum() - total) < 0.01


def test_converted_journeys_equal_orders() -> None:
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["converted_within_7d"])
    orders = pd.read_parquet(CLEAN / "order.parquet", columns=["order_id"])
    assert int(journeys["converted_within_7d"].sum()) == len(orders) == 20_343


# ---------------------------------------------------------------------------
# P2.13 — join integrity and the allocation rule
# ---------------------------------------------------------------------------
def test_join_integrity_coverage() -> None:
    joins = pd.read_csv(AUDIT / "join_integrity.csv").set_index("check_id")

    assert joins.loc["J03", "unmatched"] == 0
    assert joins.loc["J03", "match_pct"] == 100.0
    assert joins.loc["J02", "match_pct"] > 99.99

    # J01 unmatched rows must all be anonymous, never orphan customer ids.
    journeys = pd.read_parquet(CLEAN / "journey.parquet", columns=["customer_id"])
    assert int(joins.loc["J01", "unmatched"]) == int(journeys["customer_id"].isna().sum())


def test_campaign_region_allocation_sums_to_one() -> None:
    allocation = pd.read_csv(AUDIT / "campaign_region_allocation.csv")

    assert set(allocation["allocation_method"]) == {"session_share", "target_region_full"}
    sums = allocation.groupby("campaign_id")["share"].sum()
    assert len(sums) == 60
    assert (sums.round(9) == 1).all()
    assert allocation["share"].between(0, 1).all()


# ---------------------------------------------------------------------------
# P2.14 — row reconciliation
# ---------------------------------------------------------------------------
def test_row_reconciliation_has_no_unexplained_rows() -> None:
    reconciliation = pd.read_csv(AUDIT / "row_reconciliation.csv")

    assert len(reconciliation) == 9
    assert reconciliation["reason"].notna().all()
    assert reconciliation["dq_id"].notna().all()
    assert (reconciliation["reason"].astype(str).str.strip() != "").all()
    assert set(reconciliation["table"]) == set(EXPECTED_ROWS)


def test_row_reconciliation_balances() -> None:
    reconciliation = pd.read_csv(AUDIT / "row_reconciliation.csv")
    by_table = reconciliation.set_index("table")

    # Dedupe rows: rows in == rows out + removed.
    for table in ["customer_dim", "touchpoint", "campaign_day", "channel_region_daily"]:
        row = by_table.loc[table]
        assert row["rows_in"] == row["rows_out"] + row["rows_removed"], table

    # The customer split accounts for every raw row.
    assert by_table.loc["customer_dim", "rows_in"] == (
        by_table.loc["customer_dim", "rows_out"] + by_table.loc["customer_history", "rows_out"]
    )

    # Aggregation rows are identities at their key grain.
    for table in ["journey", "order", "session", "calendar"]:
        row = by_table.loc[table]
        assert row["rows_in"] == row["rows_out"]
        assert row["rows_removed"] == 0


# ---------------------------------------------------------------------------
# P2.15 — the clean data dictionary
# ---------------------------------------------------------------------------
def test_data_dictionary_describes_every_column() -> None:
    dictionary = pd.read_csv(TABLES / "clean_data_dictionary.csv")

    actual = set()
    for table in EXPECTED_ROWS:
        frame = pd.read_parquet(CLEAN / f"{table}.parquet")
        actual |= {(table, column) for column in frame.columns}

    recorded = set(zip(dictionary["table"], dictionary["column"]))
    assert recorded == actual, f"undescribed: {sorted(actual - recorded)}"
    assert dictionary["description"].notna().all()
    assert (dictionary["description"].astype(str).str.strip() != "").all()


def test_every_money_column_is_labelled() -> None:
    dictionary = pd.read_csv(TABLES / "clean_data_dictionary.csv")
    money = dictionary[dictionary["column"].str.endswith("_inr")]
    assert (money["is_money"] == "Y").all()
    assert (dictionary.loc[dictionary["is_money"] == "Y", "column"].str.endswith("_inr")).all()


# ---------------------------------------------------------------------------
# Missingness policy still complete after the new tables
# ---------------------------------------------------------------------------
def test_missingness_policy_covers_every_null_column() -> None:
    policy = pd.read_csv(TABLES / "missingness_policy.csv")

    actual = set()
    for table in EXPECTED_ROWS:
        frame = pd.read_parquet(CLEAN / f"{table}.parquet")
        actual |= {(table, column) for column in frame.columns if frame[column].isna().any()}

    recorded = set(zip(policy["table"], policy["column"]))
    assert recorded == actual, f"unclassified: {sorted(actual - recorded)}"
    assert set(policy["classification"]) <= {"structural", "error", "fill"}
    assert (policy["classification"] == "fill").sum() == 0


# ---------------------------------------------------------------------------
# DQ log completeness for the phase
# ---------------------------------------------------------------------------
def test_dq_log_lists_every_material_phase_2_change() -> None:
    text = DQ_LOG.read_text(encoding="utf-8")
    expected = {f"DQ-{n:03d}" for n in range(10, 21)}
    missing = {dq for dq in expected if f"### {dq} |" not in text}
    assert not missing, f"missing DQ entries: {sorted(missing)}"
