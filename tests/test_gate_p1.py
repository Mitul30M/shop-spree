"""Gate 1 — raw data audit (PLAN.md P1.12).

Gate 1 requires: every claim checked, every discrepancy logged, and an audit report
written — with no data modified. These tests assert the audit artefacts exist, agree
with each other, and record the known discrepancies **explained rather than resolved
by force**.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from shopsphere.timeutils import (
    SOURCE_LOCAL_TZ,
    FORMAT_IST,
    FORMAT_MISSING,
    FORMAT_NAIVE,
    FORMAT_UTC,
    classify_event_timestamp_format,
    parse_event_timestamp,
    parse_utc,
)

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "outputs" / "audit"
REPORT = AUDIT / "data_audit_report.md"

REQUIRED_AUDIT_FILES = [
    "schema_profile_customer.csv",
    "schema_profile_touchpoint.csv",
    "schema_profile_campaign_daily.csv",
    "schema_profile_channel_region_daily.csv",
    "key_uniqueness.csv",
    "dictionary_claims_check.csv",
    "categorical_inventory.csv",
    "campaign_prefix_check.csv",
    "timestamp_audit.csv",
    "naive_timestamp_zone_test.csv",
    "reported_date_drift.csv",
    "date_ranges.csv",
    "business_date_basis.csv",
    "referential_integrity.csv",
    "outcome_structure.csv",
    "implausible_values.csv",
    "spend_by_channel.csv",
    "budget_window.csv",
    "budget_window_summary.csv",
]


def summary() -> dict[str, str]:
    """Return ``budget_window_summary.csv`` as a plain field -> string dict."""
    frame = pd.read_csv(AUDIT / "budget_window_summary.csv")
    return {str(k): str(v) for k, v in zip(frame["field"], frame["value"])}


# ---------------------------------------------------------------------------
# Artefacts exist
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", REQUIRED_AUDIT_FILES)
def test_required_audit_table_exists(name: str) -> None:
    path = AUDIT / name
    assert path.exists(), f"missing audit table: {path}"
    assert path.stat().st_size > 0


def test_audit_report_exists_and_covers_the_gate_topics() -> None:
    assert REPORT.exists(), "run the Phase 1 notebook to regenerate the audit report"
    text = REPORT.read_text(encoding="utf-8")

    assert len(text) > 4_000
    for section in ["## 1. What we audited", "## 2. Headline findings", "## 3. Keys and duplicates",
                    "## 5. Timestamps", "## 6. Referential integrity", "## 7. Outcome structure",
                    "## 8. Implausible values", "## 9. Spend", "## 10. What Phase 2 will do"]:
        assert section in text, f"audit report is missing section: {section}"

    assert "synthetic" in text.lower(), "S20 requires the report to declare the data synthetic"
    assert "INR" in text, "money must be labelled"
    assert "before Phase 2 touches it" in text, "the report must state no data was modified"


# ---------------------------------------------------------------------------
# P1.03 — claims checked, failures explained
# ---------------------------------------------------------------------------
def test_claims_check_has_no_unresolved_rows() -> None:
    claims = pd.read_csv(AUDIT / "dictionary_claims_check.csv")
    assert len(claims) >= 32
    assert set(claims["match"].dropna().unique()) <= {"Y", "N"}

    failed = claims[claims["match"] == "N"]
    notes = failed["note"].fillna("").astype(str).str.strip()
    assert notes.ne("").all(), "every failed claim must carry an explanation, not a silent gap"


def test_only_the_known_claim_fails() -> None:
    claims = pd.read_csv(AUDIT / "dictionary_claims_check.csv")
    failed_ids = set(claims.loc[claims["match"] == "N", "claim_id"])
    assert failed_ids == {"C26"}, f"unexpected claim failures: {sorted(failed_ids)}"

    row = claims.loc[claims["claim_id"] == "C26"].iloc[0]
    assert row["observed"].endswith("%")
    assert float(row["observed"].rstrip("%")) < 0.9


# ---------------------------------------------------------------------------
# P1.02 — duplicates match the brief
# ---------------------------------------------------------------------------
def test_key_duplicates_match_the_brief() -> None:
    keys = pd.read_csv(AUDIT / "key_uniqueness.csv")
    by_key = {row.key: row for row in keys.itertuples()}

    assert by_key["customer_id"].duplicate_rows_beyond_first == 150
    assert by_key["touchpoint_id"].duplicate_rows_beyond_first == 700
    assert by_key["performance_date + campaign_id"].duplicate_key_count == 80

    normalised = by_key["date + channel + region (normalised region)"]
    assert normalised.is_unique
    assert normalised.duplicate_key_count == 0


# ---------------------------------------------------------------------------
# P1.05 — one parse rule, tested directly
# ---------------------------------------------------------------------------
def test_parse_event_timestamp_honours_explicit_offsets() -> None:
    series = pd.Series(["2024-07-31T14:56:02Z", "2025-03-05T14:34:34+05:30"])
    parsed = parse_event_timestamp(series)

    assert parsed.iloc[0] == pd.Timestamp("2024-07-31T14:56:02Z")
    # 14:34:34 IST is 09:04:34 UTC
    assert parsed.iloc[1] == pd.Timestamp("2025-03-05T09:04:34Z")
    assert str(parsed.dt.tz) == "UTC"


def test_parse_event_timestamp_reads_offsetless_values_as_ist() -> None:
    parsed = parse_event_timestamp(pd.Series(["2025-11-17T04:13:38"]))
    # 04:13:38 IST == 22:43:38 UTC on the previous day
    assert parsed.iloc[0] == pd.Timestamp("2025-11-16T22:43:38Z")


def test_parse_event_timestamp_does_not_raise_on_bad_values() -> None:
    parsed = parse_event_timestamp(pd.Series(["not a timestamp", None]))
    assert parsed.isna().all()


def test_classify_event_timestamp_formats() -> None:
    series = pd.Series(
        ["2024-01-01T00:00:00Z", "2024-01-01T00:00:00+05:30", "2024-01-01T00:00:00", None]
    )
    assert list(classify_event_timestamp_format(series)) == [
        FORMAT_UTC,
        FORMAT_IST,
        FORMAT_NAIVE,
        FORMAT_MISSING,
    ]


def test_parse_utc_handles_plain_iso() -> None:
    parsed = parse_utc(pd.Series(["2026-05-16T23:59:00Z"]))
    assert parsed.iloc[0] == pd.Timestamp("2026-05-16T23:59:00Z")


def test_source_local_timezone_is_kolkata() -> None:
    """The offset-less timestamps are IST wall-clock (DQ-006)."""
    assert SOURCE_LOCAL_TZ == "Asia/Kolkata"


def test_offsetless_timestamps_reconcile_better_as_ist() -> None:
    zone = pd.read_csv(AUDIT / "naive_timestamp_zone_test.csv")
    matches = {row.reading: float(row.match_pct) for row in zone.itertuples()}

    assert matches["read as IST (+05:30)"] > matches["read as UTC"] + 20
    assert matches["read as IST (+05:30)"] > 99


def test_no_events_fall_outside_the_declared_period_under_the_correct_rule() -> None:
    ranges = pd.read_csv(AUDIT / "date_ranges.csv")
    enforced = ranges[ranges["window_check"] == "enforced"]
    assert len(enforced) >= 3

    outside = enforced["rows_before_window"] + enforced["rows_after_window"]
    assert int(outside.sum()) == 0

    event_row = ranges[(ranges["table"] == "touchpoint") & (ranges["column"] == "event_timestamp")]
    assert event_row.iloc[0]["min_date"] == "2024-07-01"
    assert event_row.iloc[0]["max_date"] == "2026-06-30"


# ---------------------------------------------------------------------------
# P1.06 — referential integrity, including the known discrepancy
# ---------------------------------------------------------------------------
def test_referential_integrity_matches_expectations() -> None:
    ref = pd.read_csv(AUDIT / "referential_integrity.csv")
    by_id = {row.check_id: row for row in ref.itertuples()}

    for passing in ["R01", "R03", "R04", "R05", "R06", "R07"]:
        assert by_id[passing].violations == 0, f"{passing} should have no violations"

    assert by_id["R02"].violations == 15_655  # anonymous, informational not a defect
    assert by_id["R08"].violations == 10_661
    assert by_id["R08"].status == "DISCREPANCY"


# ---------------------------------------------------------------------------
# P1.07 — outcome structure and modelling population
# ---------------------------------------------------------------------------
def test_outcome_structure_invariants() -> None:
    outcomes = pd.read_csv(AUDIT / "outcome_structure.csv")
    value = {row.metric: int(row.value) for row in outcomes.itertuples()}

    assert value["journeys"] == 120_000
    assert value["journeys where converted_within_7d varies"] == 0
    assert value["purchase-only fields present on non-purchase rows"] == 0
    assert value["journeys with 0 purchase rows"] + value["journeys with 1 purchase row"] + value[
        "journeys with 2+ purchase rows"
    ] == 120_000
    assert value["journeys where purchase precedes first product_view"] == 0


def test_modelling_population_is_reduced_and_stated() -> None:
    outcomes = pd.read_csv(AUDIT / "outcome_structure.csv")
    value = {row.metric: int(row.value) for row in outcomes.itertuples()}

    no_view = value["journeys with no product_view"]
    assert no_view == 45_683
    assert value["journeys"] - no_view == 74_317
    assert value["journeys with a purchase but no product_view"] == 2_036


# ---------------------------------------------------------------------------
# P1.08 — implausible values listed, nothing clipped
# ---------------------------------------------------------------------------
def test_implausible_values_are_listed_not_corrected() -> None:
    implausible = pd.read_csv(AUDIT / "implausible_values.csv")
    flagged = {row.check_id: int(row.flagged) for row in implausible.itertuples()}

    assert flagged["I01"] == 75    # age < 18
    assert flagged["I02"] == 86    # age > 80
    assert flagged["I05"] == 2_395  # negative contribution margin: kept, not clipped
    assert flagged["I07"] == 0     # discount never exceeds order value
    assert flagged["I11"] == 0     # no channel-region spend overrun
    assert flagged["I12"] == 2_172  # campaign overruns are real
    assert flagged["I13"] == 30_660  # competitor index is on a mixed scale


# ---------------------------------------------------------------------------
# P1.09 / P1.10 — paid boundary and the budget window
# ---------------------------------------------------------------------------
def test_campaign_table_holds_only_the_paid_channels() -> None:
    meta = summary()
    assert meta["campaign_table_channels"] == "Affiliate, Display, Email, Paid Search, Paid Social"


def test_non_paid_channels_are_excluded_from_paid_share() -> None:
    spend = pd.read_csv(AUDIT / "spend_by_channel.csv")
    paid = spend[spend["is_paid"] == "Y"]
    non_paid = spend[spend["is_paid"] == "N"]

    assert len(paid) == 5
    assert set(non_paid["channel"]) == {"Organic", "Direct"}

    # All-period shares cover every channel and must add to 100 (4dp rounding allowed).
    assert abs(spend["share_of_all_spend_pct"].sum() - 100) < 1e-3
    assert non_paid["share_of_all_spend_pct"].sum() > 15

    # The budget window is paid-only: non-paid rows carry no paid share at all.
    window = pd.read_csv(AUDIT / "budget_window.csv")
    assert window.loc[window["is_paid"] == "N", "share_of_paid_spend_pct"].isna().all()


def test_budget_window_is_the_last_90_observed_days() -> None:
    meta = summary()

    assert meta["window_end"] == "2026-06-30"
    assert meta["window_start"] == "2026-04-02"
    assert int(meta["dates_in_window"]) == 90
    assert meta["tables_end_together"] == "Y"
    assert meta["max_date_channel_region"] == meta["max_date_campaign"] == "2026-06-30"
    assert "Baseline" in meta["scenarios_in_window"]


def test_window_total_equals_the_sum_of_its_channel_rows() -> None:
    """Guards the bug class where per-channel rows and totals disagree."""
    meta = summary()
    window = pd.read_csv(AUDIT / "budget_window.csv")

    paid_total = float(window.loc[window["is_paid"] == "Y", "spend_inr"].sum())
    assert abs(paid_total - float(meta["paid_spend_observed_inr"])) < 0.01
    # Shares are rounded to 4dp, so the sum may sit a hair off 100.
    assert abs(window.loc[window["is_paid"] == "Y", "share_of_paid_spend_pct"].sum() - 100) < 1e-3


def test_null_spend_is_quantified_rather_than_zero_filled() -> None:
    meta = summary()

    assert int(meta["paid_null_spend_rows_in_window"]) > 0
    observed = float(meta["paid_spend_observed_inr"])
    proxy = float(meta["paid_spend_null_proxy_inr"])
    assert proxy > observed, "filling null spend can only raise the total"
    assert float(meta["paid_spend_gap_pct"]) < 1.0, "the null-spend sensitivity is small but reported"


def test_channels_below_the_floor_are_identified() -> None:
    meta = summary()
    assert meta["channels_below_floor"] == "Display, Email"

    window = pd.read_csv(AUDIT / "budget_window.csv")
    below = set(window.loc[window["below_floor"] == "Y", "channel"])
    assert below == {"Display", "Email"}
    assert (window.loc[window["below_floor"] == "Y", "share_of_paid_spend_pct"] < 8.0).all()
