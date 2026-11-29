"""Cleaning and the relational model (PLAN.md Phase 2).

Rules that every function here obeys:

* ``data/raw`` and ``data/interim`` are never modified; functions return new frames.
* Category normalisation is an **explicit lookup**, never a guess. An unmapped value
  raises rather than passing through.
* A dedupe keeps the latest row by its declared timestamp and **proves** that the rows
  being collapsed differed only in that timestamp.
* Missing values are preserved as missing. Nothing is zero-filled or imputed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from shopsphere.timeutils import SOURCE_LOCAL_TZ, parse_event_timestamp, parse_utc

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAPPING_DIR = PROJECT_ROOT / "config" / "mappings"

#: Logical name -> file in ``config/mappings/``.
MAPPING_FILES: dict[str, str] = {
    "gender": "gender_map.csv",
    "region": "region_map.csv",
}

MAPPING_COLUMNS = ("raw_value", "canonical")


# ---------------------------------------------------------------------------
# P2.01 — explicit mappings
# ---------------------------------------------------------------------------
def load_mapping(name: str, mapping_dir: Path | str | None = None) -> dict[str, str]:
    """Load a mapping file as ``{raw_value: canonical}``.

    Raises if the file is missing, malformed, or maps the same raw value twice — a
    silently overwritten mapping entry would make cleaning non-reproducible.
    """
    filename = MAPPING_FILES.get(name, name)
    path = Path(mapping_dir or MAPPING_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"Mapping file missing: {path}")

    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if tuple(frame.columns) != MAPPING_COLUMNS:
        raise ValueError(f"{path}: expected columns {MAPPING_COLUMNS}, got {tuple(frame.columns)}")
    if frame["raw_value"].duplicated().any():
        dupes = sorted(frame.loc[frame["raw_value"].duplicated(), "raw_value"].unique())
        raise ValueError(f"{path}: duplicate raw_value entries: {dupes}")
    if (frame["canonical"].str.strip() == "").any():
        raise ValueError(f"{path}: empty canonical value")

    return dict(zip(frame["raw_value"], frame["canonical"]))


def mapping_report(
    series: pd.Series, mapping: Mapping[str, str], *, table: str, column: str
) -> dict[str, Any]:
    """Describe how a mapping applies to one column, without changing anything."""
    observed = series.dropna().astype(str)
    unmapped = sorted(set(observed.unique()) - set(mapping))
    mapped = series.map(dict(mapping))

    not_null = series.notna()
    changed = int((mapped[not_null] != series[not_null]).sum())

    return {
        "table": table,
        "column": column,
        "rows": len(series),
        "raw_distinct": int(observed.nunique()),
        "canonical_distinct": int(mapped.dropna().nunique()),
        "unmapped_distinct": len(unmapped),
        "unmapped_values": " | ".join(unmapped),
        "nulls_preserved": int(series.isna().sum()),
        "rows_relabelled": changed,
        "status": "PASS" if not unmapped else "FAIL",
    }


def apply_mapping(series: pd.Series, mapping: Mapping[str, str], *, column: str) -> pd.Series:
    """Map raw labels to canonical ones, raising on any unmapped value."""
    mapped = series.map(dict(mapping))
    unmapped = series.notna() & mapped.isna()
    if unmapped.any():
        values = sorted(series[unmapped].astype(str).unique().tolist())
        raise ValueError(
            f"{column}: {int(unmapped.sum())} rows have values with no mapping: {values}"
        )
    return mapped


def mapping_application_report(
    frames: Mapping[str, pd.DataFrame],
    gender_map: Mapping[str, str],
    region_map: Mapping[str, str],
) -> pd.DataFrame:
    """Coverage report for every column the mappings touch."""
    return pd.DataFrame(
        [
            mapping_report(
                frames["customer"]["gender"], gender_map, table="customer", column="gender"
            ),
            mapping_report(
                frames["customer"]["region"], region_map, table="customer", column="region"
            ),
            mapping_report(
                frames["channel_region_daily"]["region"],
                region_map,
                table="channel_region_daily",
                column="region",
            ),
        ]
    )


# ---------------------------------------------------------------------------
# Dedupe primitives
# ---------------------------------------------------------------------------
def keep_latest(
    frame: pd.DataFrame, keys: Sequence[str], timestamp_column: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a frame into the latest row per key and the superseded rows.

    "Latest" is the maximum ``timestamp_column`` within the key. Returns
    ``(kept, dropped)`` with fresh, contiguous indexes.
    """
    keys = list(keys)
    timestamps = parse_utc(frame[timestamp_column])
    if timestamps.isna().any():
        raise ValueError(f"{timestamp_column} contains unparseable timestamps")

    ordered = frame.assign(_dedupe_ts=timestamps).sort_values(
        ["_dedupe_ts", *keys], kind="mergesort"
    )
    keep_mask = ~ordered.duplicated(subset=keys, keep="last")

    kept = ordered.loc[keep_mask].drop(columns="_dedupe_ts").reset_index(drop=True)
    dropped = ordered.loc[~keep_mask].drop(columns="_dedupe_ts").reset_index(drop=True)
    return kept, dropped


def differing_columns_within_groups(
    frame: pd.DataFrame, keys: Sequence[str], *, ignore: Iterable[str] = ()
) -> dict[str, int]:
    """Return ``{column: number_of_groups_that_differ}`` for duplicated key groups.

    ``ignore`` names the column(s) allowed to differ — normally the lineage
    timestamp that decides which row survives.
    """
    keys = list(keys)
    ignored = set(ignore)
    duplicated = frame[frame.duplicated(subset=keys, keep=False)]
    if duplicated.empty:
        return {}

    grouped = duplicated.groupby(keys, dropna=False)
    differences: dict[str, int] = {}
    for column in frame.columns:
        if column in ignored:
            continue
        counts = grouped[column].nunique(dropna=False)
        differing = int((counts > 1).sum())
        if differing:
            differences[column] = differing
    return differences


def assert_identical_except(
    frame: pd.DataFrame, keys: Sequence[str], *, ignore: Iterable[str], table: str
) -> None:
    """Raise unless duplicated key groups are identical once ``ignore`` is excluded."""
    differences = differing_columns_within_groups(frame, keys, ignore=ignore)
    if differences:
        detail = ", ".join(f"{column} ({n} groups)" for column, n in differences.items())
        raise ValueError(
            f"{table}: duplicate keys differ in columns other than {sorted(ignore)}: {detail}"
        )


# ---------------------------------------------------------------------------
# P2.02 / P2.03 / P2.04 — the three dedupes
# ---------------------------------------------------------------------------
def normalise_customer(
    frame: pd.DataFrame, gender_map: Mapping[str, str], region_map: Mapping[str, str]
) -> pd.DataFrame:
    """Add canonical ``gender`` / ``region`` beside the retained raw labels."""
    out = frame.rename(columns={"gender": "gender_raw", "region": "region_raw"})
    out["gender"] = apply_mapping(out["gender_raw"], gender_map, column="customer.gender")
    out["region"] = apply_mapping(out["region_raw"], region_map, column="customer.region")
    return out


def dedupe_customer(
    frame: pd.DataFrame, gender_map: Mapping[str, str], region_map: Mapping[str, str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.02 — one row per customer (latest snapshot) plus the superseded snapshots."""
    latest, superseded = keep_latest(frame, ["customer_id"], "record_updated_ts_utc")
    dim = normalise_customer(latest, gender_map, region_map)
    history = normalise_customer(superseded, gender_map, region_map)
    return dim, history


def dedupe_touchpoint(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.03 — drop duplicated ``touchpoint_id`` after proving the rows are identical."""
    assert_identical_except(
        frame, ["touchpoint_id"], ignore=["ingestion_ts_utc"], table="touchpoint"
    )
    return keep_latest(frame, ["touchpoint_id"], "ingestion_ts_utc")


def dedupe_campaign_day(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.04 — drop duplicated campaign-days after proving the metrics are identical."""
    assert_identical_except(
        frame,
        ["performance_date", "campaign_id"],
        ignore=["record_loaded_ts_utc"],
        table="campaign_daily",
    )
    return keep_latest(frame, ["performance_date", "campaign_id"], "record_loaded_ts_utc")


# ---------------------------------------------------------------------------
# Evidence tables
# ---------------------------------------------------------------------------
def duplicate_proof(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Prove, per key, which columns differ inside duplicate groups."""
    specs = [
        ("customer", ["customer_id"], "record_updated_ts_utc"),
        ("touchpoint", ["touchpoint_id"], "ingestion_ts_utc"),
        ("campaign_daily", ["performance_date", "campaign_id"], "record_loaded_ts_utc"),
    ]

    rows: list[dict[str, Any]] = []
    for table, keys, timestamp_column in specs:
        frame = frames[table]
        duplicated = frame[frame.duplicated(subset=keys, keep=False)]
        differences = differing_columns_within_groups(frame, keys, ignore=[timestamp_column])
        rows.append(
            {
                "table": table,
                "key_columns": " + ".join(keys),
                "lineage_column": timestamp_column,
                "rows_in_duplicate_groups": len(duplicated),
                "duplicate_keys": int(duplicated.groupby(keys, dropna=False).ngroups),
                "columns_compared": len(frame.columns) - 1,
                "columns_differing": ", ".join(sorted(differences)) or "none",
                "n_differing_columns": len(differences),
                "identical_except_lineage": "Y" if not differences else "N",
            }
        )
    return pd.DataFrame(rows)


def dedupe_counts(
    customer_in: int, customer_dim: int, customer_history: int,
    touchpoint_in: int, touchpoint_out: int,
    campaign_in: int, campaign_out: int,
) -> pd.DataFrame:
    """Row accounting for the three dedupes (feeds the P2.14 reconciliation)."""
    return pd.DataFrame(
        [
            {"table": "customer_dim", "rows_in": customer_in, "rows_out": customer_dim,
             "rows_removed": customer_in - customer_dim, "reason": "latest snapshot per customer"},
            {"table": "customer_history", "rows_in": 0, "rows_out": customer_history,
             "rows_removed": 0, "reason": "superseded snapshots retained"},
            {"table": "touchpoint", "rows_in": touchpoint_in, "rows_out": touchpoint_out,
             "rows_removed": touchpoint_in - touchpoint_out, "reason": "latest ingestion per touchpoint_id"},
            {"table": "campaign_day", "rows_in": campaign_in, "rows_out": campaign_out,
             "rows_removed": campaign_in - campaign_out, "reason": "latest load per campaign-day"},
        ]
    )


# ---------------------------------------------------------------------------
# P2.05 — channel-region-day
# ---------------------------------------------------------------------------
def prepare_channel_region(
    frame: pd.DataFrame,
    region_map: Mapping[str, str],
    *,
    expected_rows: int | None = None,
) -> pd.DataFrame:
    """Normalise region, flag missing spend, and assert the grain is unchanged.

    ``spend_inr`` nulls stay null and gain ``is_spend_missing``; they are never
    zero-filled (S3). Normalisation is a relabel, so the row count must not move.
    """
    out = frame.rename(columns={"region": "region_raw"})
    out["region"] = apply_mapping(out["region_raw"], region_map, column="channel_region_daily.region")
    out["is_spend_missing"] = out["spend_inr"].isna()

    if len(out) != len(frame):
        raise AssertionError(f"channel-region row count changed: {len(frame)} -> {len(out)}")
    if expected_rows is not None and len(out) != expected_rows:
        raise AssertionError(f"expected {expected_rows} channel-region rows, got {len(out)}")

    keys = ["performance_date", "channel", "region"]
    duplicated = int(out.duplicated(keys).sum())
    if duplicated:
        raise AssertionError(f"channel-region key not unique after normalisation: {duplicated} dupes")

    return out


# ---------------------------------------------------------------------------
# P2.06 — timestamps and the business-date basis
# ---------------------------------------------------------------------------
def add_event_time_columns(touchpoint: pd.DataFrame) -> pd.DataFrame:
    """Add UTC/IST event timestamps and dates, and the declared ``business_date``.

    ``business_date`` is the **UTC** calendar date (DQ-014). ``event_date_reported``
    is kept untouched for audit only and is never used for joins.
    """
    timestamps = parse_event_timestamp(touchpoint["event_timestamp"])
    if timestamps.isna().any():
        raise ValueError("event_timestamp contains unparseable values")

    ist = timestamps.dt.tz_convert(SOURCE_LOCAL_TZ)
    out = touchpoint.assign(
        event_ts_utc=timestamps,
        event_ts_ist=ist,
        event_date_utc=timestamps.dt.tz_localize(None).dt.normalize(),
        event_date_ist=ist.dt.tz_localize(None).dt.normalize(),
    )
    out["business_date"] = out["event_date_utc"]
    return out


def _comparison_row(test: str, basis: str, joined: pd.DataFrame) -> dict[str, Any]:
    """Summarise a touchpoint-vs-platform daily comparison."""
    touchpoint_value = joined["touchpoint_value"].fillna(0).astype(float)
    platform_value = joined["platform_value"].fillna(0).astype(float)
    difference = touchpoint_value - platform_value

    both_vary = touchpoint_value.std() > 0 and platform_value.std() > 0
    correlation = float(touchpoint_value.corr(platform_value)) if both_vary else float("nan")
    platform_total = float(platform_value.sum())

    return {
        "test": test,
        "basis": basis,
        "pairs": len(joined),
        "touchpoint_total": int(touchpoint_value.sum()),
        "platform_total": int(platform_total),
        "exact_pairs": int((difference == 0).sum()),
        "abs_difference": int(difference.abs().sum()),
        "ratio_touchpoint_to_platform": (
            round(float(touchpoint_value.sum()) / platform_total, 4) if platform_total else float("nan")
        ),
        "correlation": round(correlation, 4),
        "platform_cells_without_touchpoints": int(joined["touchpoint_value"].isna().sum()),
        "touchpoint_cells_without_platform": int(joined["platform_value"].isna().sum()),
    }


def business_date_reconciliation(
    touchpoint: pd.DataFrame,
    campaign_day: pd.DataFrame,
    channel_region: pd.DataFrame,
) -> pd.DataFrame:
    """Test UTC against IST as the business-date basis (P2.06).

    Two kinds of test, because they fail differently:

    * **Orders** should reconcile almost exactly: every purchase event belongs to one
      channel-region-day, so a wrong date basis moves orders into neighbouring cells.
    * **Campaign volumes** cannot reconcile in magnitude — the touchpoint table is a
      journey sample, not a census of 95M impressions — so only the *shape* can be
      compared, via correlation.
    """
    results: list[dict[str, Any]] = []

    for basis, date_column in (("UTC", "event_date_utc"), ("IST", "event_date_ist")):
        purchases = touchpoint.loc[touchpoint["event_type"] == "purchase"]
        counts = (
            purchases.groupby([date_column, "channel", "region_observed"], observed=True)
            .size()
            .rename("touchpoint_value")
            .reset_index()
            .rename(columns={date_column: "business_date", "region_observed": "region"})
        )
        platform = channel_region[["performance_date", "channel", "region", "total_orders"]].rename(
            columns={"performance_date": "business_date", "total_orders": "platform_value"}
        )
        joined = platform.merge(counts, on=["business_date", "channel", "region"], how="outer")
        results.append(_comparison_row("purchases vs total_orders", basis, joined))

        for event_type, platform_column in (
            ("click", "clicks"),
            ("impression", "impressions"),
            ("landing_view", "landing_page_sessions"),
        ):
            counts = (
                touchpoint.loc[touchpoint["event_type"] == event_type]
                .groupby([date_column, "campaign_id"], observed=True)
                .size()
                .rename("touchpoint_value")
                .reset_index()
                .rename(columns={date_column: "business_date"})
            )
            platform = campaign_day[
                ["performance_date", "campaign_id", platform_column]
            ].rename(columns={"performance_date": "business_date", platform_column: "platform_value"})
            joined = platform.merge(counts, on=["business_date", "campaign_id"], how="outer")
            results.append(_comparison_row(f"{event_type} vs {platform_column}", basis, joined))

    return pd.DataFrame(results)


# ---------------------------------------------------------------------------
# P2.07 — implausible-value policy
# ---------------------------------------------------------------------------
AGE_MIN, AGE_MAX = 18, 80


def add_age_clean(customer: pd.DataFrame) -> pd.DataFrame:
    """Add ``age_clean``: null outside 18–80 and null when already missing.

    The original ``age`` is never modified and no customer is dropped.
    """
    age = customer["age"]
    return customer.assign(age_clean=age.where(age.between(AGE_MIN, AGE_MAX)))


def implausible_policy(
    customer: pd.DataFrame,
    touchpoint: pd.DataFrame,
    campaign_day: pd.DataFrame,
    channel_region: pd.DataFrame,
) -> pd.DataFrame:
    """Record a decision for every implausible-value check from P1.08."""
    purchases = touchpoint.loc[touchpoint["event_type"] == "purchase"]
    order_value = purchases["order_value_inr"]
    margin = purchases["contribution_margin_inr"]

    counts = {
        "I01": int((customer["age"] < AGE_MIN).sum()),
        "I02": int((customer["age"] > AGE_MAX).sum()),
        "I03": int((order_value <= 0).sum()),
        "I04": int((order_value > order_value.quantile(0.999)).sum()),
        "I05": int((margin < 0).sum()),
        "I06": int((margin > order_value).sum()),
        "I07": int((purchases["discount_value_inr"] > order_value).sum()),
        "I08": int((purchases["discount_value_inr"] / order_value > 0.90).sum()),
        "I09": int(
            (channel_region["avg_page_load_seconds"] > channel_region["avg_page_load_seconds"].quantile(0.999)).sum()
        ),
        "I10": int((channel_region["app_crash_rate"] > 0.15).sum()),
        "I11": int((channel_region["spend_inr"] > 1.05 * channel_region["allocated_budget_inr"]).sum()),
        "I12": int((campaign_day["actual_spend_inr"] > 1.05 * campaign_day["planned_budget_inr"]).sum()),
        "I13": int((channel_region["competitor_intensity_index"] > 1).sum()),
    }

    decisions: dict[str, tuple[str, str, str]] = {
        "I01": ("set null in age_clean, keep age", "Below the working range; small and sparse.", "DQ-015"),
        "I02": ("set null in age_clean, keep age", "Above the working range; small and sparse.", "DQ-015"),
        "I03": ("keep", "No zero or negative order values exist.", "DQ-015"),
        "I04": ("keep", "High-value orders are plausible; list only.", "DQ-015"),
        "I05": ("keep", "Real loss-making orders from deep discounts; a guardrail input, never clipped.", "DQ-015"),
        "I06": ("keep", "No margin exceeds its order value.", "DQ-015"),
        "I07": ("keep", "No discount exceeds its order value.", "DQ-015"),
        "I08": ("keep, flag in analysis", "Near-total discounts are real; check against margin guardrail.", "DQ-015"),
        "I09": ("keep", "Slow-load tail is a customer-experience guardrail, not a defect.", "DQ-015"),
        "I10": ("keep", "Crash-rate tail is a guardrail, not a defect.", "DQ-015"),
        "I11": ("keep", "No channel-region spend overrun exists.", "DQ-015"),
        "I12": ("keep", "Planned budget is not a cap; Phase 9 budgets from actual spend.", "DQ-015"),
        "I13": ("derive a rescaled column before use", "Mixed 0-1 and 0-100 scale; never use unscaled.", "DQ-015"),
    }
    missing = sorted(set(counts) - set(decisions))
    if missing:
        raise KeyError(f"no policy recorded for implausible checks: {missing}")

    return pd.DataFrame(
        [
            {
                "check_id": check_id,
                "rows_flagged": counts[check_id],
                "action": decisions[check_id][0],
                "rationale": decisions[check_id][1],
                "dq_id": decisions[check_id][2],
            }
            for check_id in counts
        ]
    )


# ---------------------------------------------------------------------------
# P2.08 — missingness policy
# ---------------------------------------------------------------------------
#: ``(table, column) -> (classification, action, rationale)``. Classification is one of
#: ``structural`` (the null is meaningful and stays), ``error`` (a real measurement gap,
#: flagged and never filled with zero) or ``fill`` (a logged cross-source rule).
MISSINGNESS_POLICY: dict[tuple[str, str], tuple[str, str, str]] = {
    # --- customer attributes -------------------------------------------------
    ("customer_dim", "age"): (
        "structural", "keep null", "Not provided at source; never imputed."
    ),
    ("customer_dim", "annual_income_band"): (
        "structural", "keep null", "Not provided at source; never imputed."
    ),
    ("customer_dim", "first_order_date"): (
        "structural", "keep null", "Never-purchaser: no first order exists."
    ),
    ("customer_dim", "days_since_last_purchase"): (
        "structural", "keep null", "Never-purchaser: no purchase date exists."
    ),
    ("customer_dim", "age_clean"): (
        "structural", "keep null", "Derived: null when age is missing or outside 18-80 (P2.07)."
    ),
    # --- event fields --------------------------------------------------------
    ("touchpoint", "customer_id"): (
        "structural",
        "keep null",
        "Anonymous traffic (S18): kept in funnel and attribution, excluded from customer-level effects.",
    ),
    ("touchpoint", "campaign_id"): (
        "structural", "keep null", "Organic/Direct sessions have no campaign."
    ),
    ("touchpoint", "order_id"): (
        "structural", "keep null", "Purchase-only field."
    ),
    ("touchpoint", "order_value_inr"): (
        "structural", "keep null", "Purchase-only; outcome field, never imputed (S3)."
    ),
    ("touchpoint", "discount_value_inr"): (
        "structural", "keep null", "Purchase-only; outcome field, never imputed (S3)."
    ),
    ("touchpoint", "contribution_margin_inr"): (
        "structural", "keep null", "Purchase-only; outcome field, never imputed (S3)."
    ),
    ("touchpoint", "returned_within_30d"): (
        "structural", "keep null", "Purchase-only outcome field."
    ),
    # --- platform-side gaps --------------------------------------------------
    ("campaign_day", "actual_spend_inr"): (
        "error",
        "keep null, flagged by is_actual_spend_missing",
        "Real measurement gap; never zero-filled (S3).",
    ),
    ("campaign_day", "attributed_revenue_7d_inr"): (
        "error",
        "keep null, flagged by is_attributed_revenue_missing",
        "Real measurement gap; never zero-filled (S3).",
    ),
    ("campaign_day", "incremental_conversions_estimate"): (
        "structural", "keep null", "Test-cell-only field (Creative A/B, Holdout)."
    ),
    ("campaign_day", "quality_score"): (
        "structural", "keep null", "Paid Search only; not applicable elsewhere."
    ),
    ("campaign_day", "avg_ad_position"): (
        "structural", "keep null", "Paid Search only; not applicable elsewhere."
    ),
    ("channel_region_daily", "spend_inr"): (
        "error",
        "keep null, flagged by is_spend_missing",
        "Real measurement gap; never zero-filled (S3).",
    ),
}

# customer_history carries the same attributes as the dimension.
for _column in ("age", "annual_income_band", "first_order_date", "days_since_last_purchase", "age_clean"):
    MISSINGNESS_POLICY[("customer_history", _column)] = MISSINGNESS_POLICY[("customer_dim", _column)]

# Derived tables carry the same anonymous-traffic null.
for _table in ("journey", "order", "session"):
    MISSINGNESS_POLICY[(_table, "customer_id")] = (
        "structural",
        "keep null",
        "Anonymous traffic (S18): no customer row exists; kept in funnel analysis.",
    )


def missingness_policy(tables: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Describe the meaning and treatment of every null column in the clean tables."""
    rows: list[dict[str, Any]] = []
    unclassified: list[str] = []

    for table, frame in tables.items():
        for column in frame.columns:
            nulls = int(frame[column].isna().sum())
            if nulls == 0:
                continue
            policy = MISSINGNESS_POLICY.get((table, column))
            if policy is None:
                unclassified.append(f"{table}.{column}")
                continue
            classification, action, rationale = policy
            rows.append(
                {
                    "table": table,
                    "column": column,
                    "null_count": nulls,
                    "rows": len(frame),
                    "null_pct": round(100 * nulls / len(frame), 4),
                    "classification": classification,
                    "action": action,
                    "rationale": rationale,
                }
            )

    if unclassified:
        raise KeyError(f"null columns with no missingness policy: {unclassified}")

    return pd.DataFrame(rows).sort_values(
        ["table", "classification", "column"]
    ).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P2.12 — calendar dimension
# ---------------------------------------------------------------------------
#: How to read the source's `budget_scenario` labels. `Constrained` is this dataset's
#: conservative-spend analogue; `Festival Surge` is the festival-period analogue.
SCENARIO_INTERPRETATION: dict[str, str] = {
    "Baseline": "baseline",
    "Constrained": "conservative",
    "Festival Surge": "festival surge",
}


def build_calendar(channel_region: pd.DataFrame) -> pd.DataFrame:
    """One row per date with the scenario and disruption flags.

    ``festival_period_flag`` and ``budget_scenario`` are checked to be constant across
    all channel-region cells on a date. ``weather_disruption_flag`` is **not** constant
    (it varies cell by cell), so the date row carries ``any_weather_disruption`` and the
    number of disrupted cells rather than pretending to a single date-level truth.
    """
    frame = channel_region.copy()
    frame["performance_date"] = pd.to_datetime(frame["performance_date"])

    for column in ("festival_period_flag", "budget_scenario"):
        varying = int((frame.groupby("performance_date")[column].nunique(dropna=False) > 1).sum())
        if varying:
            raise AssertionError(f"{column} varies within {varying} dates; cannot build a date row")

    calendar = (
        frame.groupby("performance_date")
        .agg(
            budget_scenario=("budget_scenario", "first"),
            festival_period_flag=("festival_period_flag", "max"),
            any_weather_disruption=("weather_disruption_flag", "max"),
            n_weather_disrupted_cells=("weather_disruption_flag", "sum"),
            n_channel_region_cells=("weather_disruption_flag", "size"),
        )
        .reset_index()
        .rename(columns={"performance_date": "date"})
    )

    unknown = sorted(set(calendar["budget_scenario"]) - set(SCENARIO_INTERPRETATION))
    if unknown:
        raise KeyError(f"no interpretation recorded for budget scenarios: {unknown}")

    calendar["scenario_interpretation"] = calendar["budget_scenario"].map(SCENARIO_INTERPRETATION)
    calendar["year"] = calendar["date"].dt.year
    calendar["month"] = calendar["date"].dt.month
    calendar["quarter"] = calendar["date"].dt.quarter
    calendar["is_weekend"] = calendar["date"].dt.dayofweek.isin([5, 6]).astype(int)

    return calendar.sort_values("date").reset_index(drop=True)


# ---------------------------------------------------------------------------
# P2.09 — journey table
# ---------------------------------------------------------------------------
def build_journey_table(touchpoint: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """One row per ``journey_id`` (120,000 rows).

    Journey-level money sums are over **orders**, and a journey with no purchase is a
    true zero, not a missing value: it has no order, so it has no order value.
    """
    ordered = touchpoint.sort_values(["event_ts_utc", "touchpoint_id"], kind="mergesort")

    first_event = ordered.drop_duplicates("journey_id", keep="first").set_index("journey_id")
    last_event = ordered.drop_duplicates("journey_id", keep="last").set_index("journey_id")

    grouped = ordered.groupby("journey_id")
    aggregates = grouped.agg(
        n_events=("touchpoint_id", "size"),
        n_sessions=("session_id", "nunique"),
        n_channels=("channel", "nunique"),
        first_event_ts_utc=("event_ts_utc", "min"),
        last_event_ts_utc=("event_ts_utc", "max"),
        first_event_date=("business_date", "min"),
        last_event_date=("business_date", "max"),
        conversion_values=("converted_within_7d", "nunique"),
    )
    if int((aggregates["conversion_values"] > 1).sum()):
        raise AssertionError("converted_within_7d is not constant within a journey")

    aggregates["channels"] = grouped["channel"].agg(
        lambda s: "|".join(sorted(s.unique()))
    )
    aggregates["converted_within_7d"] = grouped["converted_within_7d"].max()

    purchases = ordered.loc[ordered["event_type"] == "purchase"]
    order_rollup = purchases.groupby("journey_id").agg(
        n_purchase_rows=("touchpoint_id", "size"),
        n_orders=("order_id", "nunique"),
        total_order_value_inr=("order_value_inr", "sum"),
        total_discount_value_inr=("discount_value_inr", "sum"),
        total_contribution_margin_inr=("contribution_margin_inr", "sum"),
        any_return=("returned_within_30d", "max"),
    )

    # A payment failure is recorded on the checkout_start event, not on the purchase
    # row, so it must be read across *all* events in the journey.
    payment_failure = grouped["payment_failure_flag"].max()

    festival_days = set(calendar.loc[calendar["festival_period_flag"] == 1, "date"])
    ordered = ordered.assign(_festival=ordered["business_date"].isin(festival_days).astype(int))
    festival = ordered.groupby("journey_id")["_festival"].max()

    journeys = pd.DataFrame(index=aggregates.index)
    journeys["customer_id"] = first_event["customer_id"]
    journeys["is_anonymous"] = journeys["customer_id"].isna().astype(int)
    journeys["region"] = first_event["region_observed"]
    journeys["device_type"] = first_event["device_type"]
    journeys["platform"] = first_event["platform"]
    journeys["experiment_group"] = first_event["experiment_group"]
    journeys["first_event_ts_utc"] = aggregates["first_event_ts_utc"]
    journeys["last_event_ts_utc"] = aggregates["last_event_ts_utc"]
    journeys["first_event_date"] = aggregates["first_event_date"]
    journeys["last_event_date"] = aggregates["last_event_date"]
    journeys["n_events"] = aggregates["n_events"]
    journeys["n_sessions"] = aggregates["n_sessions"]
    journeys["n_channels"] = aggregates["n_channels"]
    journeys["channels"] = aggregates["channels"]
    journeys["first_touch_channel"] = first_event["channel"]
    journeys["last_touch_channel"] = last_event["channel"]
    journeys["converted_within_7d"] = aggregates["converted_within_7d"]

    # Counts and money: no purchase row means a true zero, never a missing value.
    journeys["n_purchase_rows"] = order_rollup["n_purchase_rows"].reindex(journeys.index, fill_value=0)
    journeys["n_orders"] = order_rollup["n_orders"].reindex(journeys.index, fill_value=0)
    for column in (
        "total_order_value_inr",
        "total_discount_value_inr",
        "total_contribution_margin_inr",
    ):
        journeys[column] = order_rollup[column].reindex(journeys.index, fill_value=0)

    journeys["any_return"] = order_rollup["any_return"].reindex(journeys.index, fill_value=0).fillna(0).astype(int)
    journeys["any_payment_failure"] = (
        payment_failure.reindex(journeys.index, fill_value=0).fillna(0).astype(int)
    )
    journeys["festival_flag"] = festival.reindex(journeys.index, fill_value=0).astype(int)

    return journeys.reset_index()


# ---------------------------------------------------------------------------
# P2.10 — order table
# ---------------------------------------------------------------------------
def build_order_table(touchpoint: pd.DataFrame) -> pd.DataFrame:
    """One row per ``order_id`` (20,343 rows)."""
    purchases = touchpoint.loc[touchpoint["event_type"] == "purchase"].sort_values(
        ["event_ts_utc", "touchpoint_id"], kind="mergesort"
    )
    if purchases["order_id"].duplicated().any():
        raise AssertionError("an order_id appears on more than one purchase row")

    orders_in_journey = purchases.groupby("journey_id")["order_id"].transform("count")

    orders = pd.DataFrame(
        {
            "order_id": purchases["order_id"].to_numpy(),
            "journey_id": purchases["journey_id"].to_numpy(),
            "customer_id": purchases["customer_id"].to_numpy(),
            "order_ts_utc": purchases["event_ts_utc"].to_numpy(),
            "business_date": purchases["business_date"].to_numpy(),
            "channel": purchases["channel"].to_numpy(),
            "region": purchases["region_observed"].to_numpy(),
            "device_type": purchases["device_type"].to_numpy(),
            "platform": purchases["platform"].to_numpy(),
            "experiment_group": purchases["experiment_group"].to_numpy(),
            "order_value_inr": purchases["order_value_inr"].to_numpy(),
            "discount_value_inr": purchases["discount_value_inr"].to_numpy(),
            "contribution_margin_inr": purchases["contribution_margin_inr"].to_numpy(),
            "returned_within_30d": purchases["returned_within_30d"].to_numpy(),
            "orders_in_journey": orders_in_journey.to_numpy(),
        }
    )
    orders["is_anonymous"] = orders["customer_id"].isna().astype(int)
    orders["is_multi_order_journey"] = (orders["orders_in_journey"] > 1).astype(int)
    return orders.reset_index(drop=True)


# ---------------------------------------------------------------------------
# P2.11 — session table
# ---------------------------------------------------------------------------
def build_session_table(touchpoint: pd.DataFrame, journeys: pd.DataFrame) -> pd.DataFrame:
    """One row per ``session_id`` for session-level funnels and session CVR."""
    ordered = touchpoint.sort_values(["event_ts_utc", "touchpoint_id"], kind="mergesort")

    first_event = ordered.drop_duplicates("session_id", keep="first").set_index("session_id")
    grouped = ordered.groupby("session_id")
    aggregates = grouped.agg(
        n_events=("touchpoint_id", "size"),
        n_channels=("channel", "nunique"),
        first_event_ts_utc=("event_ts_utc", "min"),
        last_event_ts_utc=("event_ts_utc", "max"),
        business_date=("business_date", "min"),
    )
    aggregates["channels"] = grouped["channel"].agg(lambda s: "|".join(sorted(s.unique())))

    present = pd.crosstab(ordered["session_id"], ordered["event_type"]) > 0
    for event_type in ("product_view", "add_to_cart", "checkout_start", "purchase"):
        if event_type in present.columns:
            aggregates[f"has_{event_type}"] = present[event_type].reindex(aggregates.index).fillna(False)
        else:
            aggregates[f"has_{event_type}"] = False

    purchases = ordered.loc[ordered["event_type"] == "purchase"]
    order_rollup = purchases.groupby("session_id").agg(
        n_orders=("order_id", "nunique"),
        order_value_inr=("order_value_inr", "sum"),
    )

    conversion = journeys.set_index("journey_id")["converted_within_7d"]

    sessions = pd.DataFrame(index=aggregates.index)
    sessions["journey_id"] = first_event["journey_id"]
    sessions["customer_id"] = first_event["customer_id"]
    sessions["is_anonymous"] = sessions["customer_id"].isna().astype(int)
    sessions["business_date"] = aggregates["business_date"]
    sessions["first_event_ts_utc"] = aggregates["first_event_ts_utc"]
    sessions["last_event_ts_utc"] = aggregates["last_event_ts_utc"]
    sessions["n_events"] = aggregates["n_events"]
    sessions["n_channels"] = aggregates["n_channels"]
    sessions["channels"] = aggregates["channels"]
    sessions["first_event_type"] = first_event["event_type"]
    for event_type in ("product_view", "add_to_cart", "checkout_start", "purchase"):
        sessions[f"has_{event_type}"] = aggregates[f"has_{event_type}"].astype(int)
    sessions["device_type"] = first_event["device_type"]
    sessions["platform"] = first_event["platform"]
    sessions["region"] = first_event["region_observed"]
    sessions["n_orders"] = order_rollup["n_orders"].reindex(sessions.index, fill_value=0)
    sessions["order_value_inr"] = order_rollup["order_value_inr"].reindex(sessions.index, fill_value=0)
    sessions["journey_converted"] = (
        sessions["journey_id"].map(conversion).fillna(0).astype(int)
    )

    return sessions.reset_index()


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build_clean_tables(
    frames: Mapping[str, pd.DataFrame],
    settings: Mapping[str, Any] | None = None,
    out_dir: Path | str | None = None,
    audit_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Build and save the Phase 2 clean tables for P2.01–P2.08.

    Writes ``customer_dim``, ``customer_history``, ``touchpoint``, ``campaign_day`` and
    ``channel_region_daily`` to the configured clean directory, plus the evidence tables
    (mapping coverage, duplicate proof, dedupe counts, business-date reconciliation,
    implausible-value policy, missingness policy).
    """
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()

    destination = Path(out_dir) if out_dir is not None else PROJECT_ROOT / settings["paths"]["clean"]
    evidence = Path(audit_dir) if audit_dir is not None else PROJECT_ROOT / settings["paths"]["audit"]
    tables_dir = PROJECT_ROOT / settings["paths"]["tables"]
    destination.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    gender_map = load_mapping("gender")
    region_map = load_mapping("region")

    mappings = mapping_application_report(frames, gender_map, region_map)
    proof = duplicate_proof(frames)

    # P2.02 / P2.07 — customers
    customer_dim, customer_history = dedupe_customer(
        frames["customer"], gender_map, region_map
    )
    customer_dim = add_age_clean(customer_dim)
    customer_history = add_age_clean(customer_history)

    # P2.03 / P2.06 — touchpoints
    touchpoint, touchpoint_dropped = dedupe_touchpoint(frames["touchpoint"])
    touchpoint = add_event_time_columns(touchpoint)

    # P2.04 — campaign-day
    campaign_day, campaign_dropped = dedupe_campaign_day(frames["campaign_daily"])
    # P2.08 — flag real gaps, never fill them
    campaign_day = campaign_day.assign(
        is_actual_spend_missing=campaign_day["actual_spend_inr"].isna(),
        is_attributed_revenue_missing=campaign_day["attributed_revenue_7d_inr"].isna(),
    )

    # P2.05 — channel-region-day
    channel_region = prepare_channel_region(
        frames["channel_region_daily"], region_map, expected_rows=len(frames["channel_region_daily"])
    )

    # P2.12 — calendar dimension (journeys need it for the festival flag)
    calendar = build_calendar(channel_region)

    # P2.09 / P2.10 / P2.11 — journey, order and session grains
    journeys = build_journey_table(touchpoint, calendar)
    orders = build_order_table(touchpoint)
    sessions = build_session_table(touchpoint, journeys)

    # Grain assertions: the derived tables must agree with the source's distinct keys.
    expected_journeys = touchpoint["journey_id"].nunique()
    expected_orders = touchpoint.loc[touchpoint["event_type"] == "purchase", "order_id"].nunique()
    expected_sessions = touchpoint["session_id"].nunique()
    expected_dates = channel_region["performance_date"].nunique()

    for frame, name, expected, keys in [
        (journeys, "journey", expected_journeys, ["journey_id"]),
        (orders, "order", expected_orders, ["order_id"]),
        (sessions, "session", expected_sessions, ["session_id"]),
        (calendar, "calendar", expected_dates, ["date"]),
    ]:
        if len(frame) != expected:
            raise AssertionError(f"{name}: built {len(frame)} rows, expected {expected}")
        if frame.duplicated(keys).any():
            raise AssertionError(f"{name}: key {keys} is not unique")

    counts = dedupe_counts(
        customer_in=len(frames["customer"]),
        customer_dim=len(customer_dim),
        customer_history=len(customer_history),
        touchpoint_in=len(frames["touchpoint"]),
        touchpoint_out=len(touchpoint),
        campaign_in=len(frames["campaign_daily"]),
        campaign_out=len(campaign_day),
    )

    # P2.06 — evidence for the business-date decision
    reconciliation = business_date_reconciliation(touchpoint, campaign_day, channel_region)

    # P2.07 / P2.08 — policies
    implausible = implausible_policy(customer_dim, touchpoint, campaign_day, channel_region)
    missingness = missingness_policy(
        {
            "customer_dim": customer_dim,
            "customer_history": customer_history,
            "touchpoint": touchpoint,
            "campaign_day": campaign_day,
            "channel_region_daily": channel_region,
            "journey": journeys,
            "order": orders,
            "session": sessions,
            "calendar": calendar,
        }
    )

    written: dict[str, Path] = {}
    for name, frame in [
        ("customer_dim", customer_dim),
        ("customer_history", customer_history),
        ("touchpoint", touchpoint),
        ("campaign_day", campaign_day),
        ("channel_region_daily", channel_region),
        ("journey", journeys),
        ("order", orders),
        ("session", sessions),
        ("calendar", calendar),
    ]:
        path = destination / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        written[name] = path

    mappings.to_csv(evidence / "mapping_application.csv", index=False)
    proof.to_csv(evidence / "duplicate_proof.csv", index=False)
    counts.to_csv(evidence / "dedupe_counts.csv", index=False)
    reconciliation.to_csv(evidence / "business_date_reconciliation.csv", index=False)
    implausible.to_csv(evidence / "implausible_policy.csv", index=False)
    missingness.to_csv(tables_dir / "missingness_policy.csv", index=False)

    return {
        "customer_dim": customer_dim,
        "customer_history": customer_history,
        "touchpoint": touchpoint,
        "campaign_day": campaign_day,
        "channel_region_daily": channel_region,
        "journey": journeys,
        "order": orders,
        "session": sessions,
        "calendar": calendar,
        "touchpoint_dropped": touchpoint_dropped,
        "campaign_dropped": campaign_dropped,
        "mappings": mappings,
        "proof": proof,
        "counts": counts,
        "reconciliation": reconciliation,
        "implausible": implausible,
        "missingness": missingness,
        "gender_map": gender_map,
        "region_map": region_map,
        "written": written,
        "out_dir": destination,
        "audit_dir": evidence,
    }
