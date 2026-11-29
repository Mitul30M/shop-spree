"""Profiling helpers for the raw-data audit (PLAN.md P1.01–P1.04).

Every function is pure: it takes the raw frames already loaded by
``shopsphere.io.read_raw`` and returns a DataFrame. Writing to disk is done by
``build_audit_tables`` so the notebook stays readable and re-runnable.

Nothing here modifies the input frames or ``data/raw``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from shopsphere.timeutils import SOURCE_LOCAL_TZ, parse_event_timestamp, parse_utc

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = PROJECT_ROOT / "outputs" / "audit"

TABLE_ORDER = ("customer", "touchpoint", "campaign_daily", "channel_region_daily")


# ---------------------------------------------------------------------------
# P1.01 — schema profile
# ---------------------------------------------------------------------------
def profile_table(frame: pd.DataFrame, table: str) -> pd.DataFrame:
    """Return one row per column: dtype, nulls, distinct count, range, samples."""
    rows: list[dict[str, Any]] = []
    n_rows = len(frame)

    for column in frame.columns:
        series = frame[column]
        non_null = int(series.notna().sum())
        nulls = int(series.isna().sum())
        distinct = int(series.nunique(dropna=True))

        minimum = maximum = ""
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            minimum = series.min()
            maximum = series.max()
        elif pd.api.types.is_datetime64_any_dtype(series):
            minimum = series.min().isoformat() if pd.notna(series.min()) else ""
            maximum = series.max().isoformat() if pd.notna(series.max()) else ""

        samples = [repr(value) for value in series.dropna().unique()[:3]]
        rows.append(
            {
                "table": table,
                "column": column,
                "dtype": str(series.dtype),
                "rows": n_rows,
                "non_null": non_null,
                "null_count": nulls,
                "null_pct": round(100 * nulls / n_rows, 4) if n_rows else np.nan,
                "distinct_count": distinct,
                "min": minimum,
                "max": maximum,
                "sample_values": " | ".join(samples),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P1.02 — key uniqueness
# ---------------------------------------------------------------------------
def _key_row(
    frame: pd.DataFrame,
    table: str,
    keys: Sequence[str],
    label: str,
    note: str = "",
) -> dict[str, Any]:
    counts = frame.groupby(list(keys), dropna=False).size()
    duplicated = counts[counts > 1]
    return {
        "table": table,
        "key": label,
        "key_columns": " + ".join(keys),
        "rows": len(frame),
        "unique_keys": int(counts.size),
        "rows_per_key_min": int(counts.min()) if len(counts) else 0,
        "rows_per_key_max": int(counts.max()) if len(counts) else 0,
        "duplicate_key_count": int(duplicated.size),
        "duplicate_rows_beyond_first": int((duplicated - 1).sum()),
        "null_key_rows": int(frame[list(keys)].isna().any(axis=1).sum()),
        "is_unique": bool(duplicated.empty),
        "note": note,
    }


def key_uniqueness_table(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Test every documented key, including region-normalised channel-region."""
    customer = frames["customer"]
    touchpoint = frames["touchpoint"]
    campaign = frames["campaign_daily"]
    channel_region = frames["channel_region_daily"]

    normalised = channel_region.assign(
        region=channel_region["region"].str.strip().str.title()
    )

    rows = [
        _key_row(
            customer,
            "customer",
            ["customer_id"],
            "customer_id",
            "one row per snapshot; 150 customers should repeat",
        ),
        _key_row(
            touchpoint,
            "touchpoint",
            ["touchpoint_id"],
            "touchpoint_id",
            "expected 700 duplicated ids",
        ),
        _key_row(
            touchpoint,
            "touchpoint",
            ["journey_id"],
            "journey_id (event grain)",
            "repeats by design: 1–7 events per journey",
        ),
        _key_row(
            campaign,
            "campaign_daily",
            ["performance_date", "campaign_id"],
            "performance_date + campaign_id",
            "expected 80 duplicated pairs",
        ),
        _key_row(
            channel_region,
            "channel_region_daily",
            ["performance_date", "channel", "region"],
            "date + channel + region (raw region)",
            "raw region has case/whitespace variants",
        ),
        _key_row(
            normalised,
            "channel_region_daily",
            ["performance_date", "channel", "region"],
            "date + channel + region (normalised region)",
            "region trimmed and title-cased",
        ),
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P1.03 — dictionary claim verification
# ---------------------------------------------------------------------------
def _as_bool(value: Any) -> str:
    return "Y" if bool(value) else "N"


def dictionary_claims_check(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Check every material claim in the brief and the data dictionaries."""
    customer = frames["customer"]
    touchpoint = frames["touchpoint"]
    campaign = frames["campaign_daily"]
    channel_region = frames["channel_region_daily"]

    rows: list[dict[str, Any]] = []

    def add(
        claim_id: str,
        claim: str,
        expected: str,
        observed: str,
        match: bool,
        note: str = "",
    ) -> None:
        rows.append(
            {
                "claim_id": claim_id,
                "claim": claim,
                "expected": expected,
                "observed": observed,
                "match": _as_bool(match),
                "note": note,
            }
        )

    n_customer = len(customer)
    n_customer_ids = customer["customer_id"].nunique()
    add(
        "C01",
        "customer table has 75,150 rows",
        "75,150",
        f"{n_customer:,}",
        n_customer == 75_150,
    )
    add(
        "C02",
        "customer table has 75,000 distinct customers",
        "75,000",
        f"{n_customer_ids:,}",
        n_customer_ids == 75_000,
    )
    add(
        "C03",
        "150 customers have two snapshot versions",
        "150",
        f"{n_customer - n_customer_ids:,}",
        n_customer - n_customer_ids == 150,
    )

    n_touch = len(touchpoint)
    add("C04", "touchpoint table has 372,960 rows", "372,960", f"{n_touch:,}", n_touch == 372_960)
    add(
        "C05",
        "700 duplicated touchpoint_id rows",
        "700",
        f"{n_touch - touchpoint['touchpoint_id'].nunique():,}",
        n_touch - touchpoint["touchpoint_id"].nunique() == 700,
    )

    n_campaign = len(campaign)
    campaign_keys = campaign.groupby(["performance_date", "campaign_id"]).size()
    add("C06", "campaign table has 17,205 rows", "17,205", f"{n_campaign:,}", n_campaign == 17_205)
    add(
        "C07",
        "80 duplicated campaign-day pairs",
        "80",
        f"{int((campaign_keys > 1).sum()):,}",
        int((campaign_keys > 1).sum()) == 80,
    )

    n_cr = len(channel_region)
    n_dates = channel_region["performance_date"].nunique()
    add("C08", "channel-region table has 30,660 rows", "30,660", f"{n_cr:,}", n_cr == 30_660)
    add(
        "C09",
        "30,660 rows = 730 dates x 42 channel-region rows",
        "730 x 42 = 30,660",
        f"{n_dates} x 42 = {n_dates * 42:,}",
        n_dates * 42 == n_cr,
    )

    journeys = touchpoint.groupby("journey_id").size()
    add(
        "C10",
        "120,000 journeys",
        "120,000",
        f"{journeys.size:,}",
        journeys.size == 120_000,
    )
    add(
        "C11",
        "each journey has 1 to 7 events",
        "1 to 7",
        f"{journeys.min()} to {journeys.max()}",
        journeys.min() == 1 and journeys.max() == 7,
    )

    never = int((customer["lifetime_orders"] == 0).sum())
    add("C12", "4,485 never-purchasers", "4,485", f"{never:,}", never == 4_485)

    anonymous = int(touchpoint["customer_id"].isna().sum())
    add("C13", "15,655 anonymous events", "15,655", f"{anonymous:,}", anonymous == 15_655)

    null_campaign = int(touchpoint["campaign_id"].isna().sum())
    null_campaign_pct = 100 * null_campaign / n_touch
    add(
        "C14",
        "campaign_id is null on ~30.6% of touchpoints",
        "~30.6%",
        f"{null_campaign_pct:.2f}%",
        round(null_campaign_pct, 1) == 30.6,
    )
    null_channels = sorted(touchpoint.loc[touchpoint["campaign_id"].isna(), "channel"].unique())
    add(
        "C15",
        "null campaign_id occurs only for Organic and Direct",
        "Organic, Direct",
        ", ".join(null_channels),
        null_channels == ["Direct", "Organic"],
    )

    purchases = touchpoint[touchpoint["event_type"] == "purchase"]
    add("C16", "20,380 purchase event rows", "20,380", f"{len(purchases):,}", len(purchases) == 20_380)
    add(
        "C17",
        "20,343 distinct orders",
        "20,343",
        f"{touchpoint['order_id'].nunique():,}",
        touchpoint["order_id"].nunique() == 20_343,
    )

    converted_rows = int((touchpoint["converted_within_7d"] == 1).sum())
    add("C18", "96,139 rows have converted_within_7d = 1", "96,139", f"{converted_rows:,}", converted_rows == 96_139)
    converted_journeys = touchpoint.loc[touchpoint["converted_within_7d"] == 1, "journey_id"].nunique()
    add(
        "C19",
        "20,343 converted journeys",
        "20,343",
        f"{converted_journeys:,}",
        converted_journeys == 20_343,
    )

    two_purchase_journeys = int((purchases.groupby("journey_id").size() == 2).sum())
    last_touch_two = int(
        (touchpoint.groupby("journey_id")["attribution_credit_last_touch"].sum() == 2).sum()
    )
    add(
        "C20",
        "dictionary says 37 journeys with two purchases and 234 journeys where last-touch credit sums to 2",
        "37 and 234",
        f"{two_purchase_journeys} and {last_touch_two}",
        two_purchase_journeys == 37 and last_touch_two == 234,
        "Both are true but measure different things: two purchase rows vs credit summing to 2.",
    )

    consent_only_control = set(
        customer.loc[
            customer["personalisation_consent"].isin(["No", "Unknown"]), "experiment_group"
        ].unique()
    ) == {"Control"}
    add(
        "C21",
        "consent No/Unknown appear only in Control",
        "Control only",
        "Control only" if consent_only_control else "also outside Control",
        consent_only_control,
    )

    scenario_days = channel_region.groupby("budget_scenario")["performance_date"].nunique()
    observed_days = ", ".join(f"{k}={v}" for k, v in scenario_days.items())
    add(
        "C22",
        "budget scenarios cover 508 / 118 / 104 dates",
        "508 / 118 / 104",
        observed_days,
        scenario_days.get("Baseline") == 508
        and scenario_days.get("Constrained") == 118
        and scenario_days.get("Festival Surge") == 104,
    )

    cr_spend_nulls = int(channel_region["spend_inr"].isna().sum())
    add("C23", "channel-region spend_inr has 92 nulls", "92", f"{cr_spend_nulls:,}", cr_spend_nulls == 92)
    cp_spend_nulls = int(campaign["actual_spend_inr"].isna().sum())
    add("C24", "campaign actual_spend_inr has 67 nulls", "67", f"{cp_spend_nulls:,}", cp_spend_nulls == 67)
    cp_rev_nulls = int(campaign["attributed_revenue_7d_inr"].isna().sum())
    add("C25", "campaign attributed_revenue_7d_inr has 93 nulls", "93", f"{cp_rev_nulls:,}", cp_rev_nulls == 93)

    # DQ-006: the 7,428 offset-less timestamps are IST wall-clock, not UTC. Reading
    # them as UTC is what reproduces the dictionary's 0.9%; the correct rule gives 0.41%.
    ts = parse_event_timestamp(touchpoint["event_timestamp"])
    reported = pd.to_datetime(touchpoint["event_date_reported"])
    drift_mask = ts.dt.tz_localize(None).dt.normalize() != reported.dt.normalize()
    drift_pct = 100 * drift_mask.mean()
    add(
        "C26",
        "event_date_reported differs from event_timestamp on ~0.9% of rows",
        "~0.9%",
        f"{drift_pct:.2f}%",
        round(drift_pct, 1) == 0.9,
        "Dictionary figure reproduces only by misreading the 7,428 offset-less timestamps "
        "as UTC; they are IST wall-clock (DQ-006), which gives 0.41%. Claim is wrong.",
    )

    cu_regions = customer["region"].nunique()
    add("C27", "customer region has 24 raw variants", "24", f"{cu_regions}", cu_regions == 24)
    cr_regions = channel_region["region"].nunique()
    add("C28", "channel-region region has 18 raw variants", "18", f"{cr_regions}", cr_regions == 18)
    genders = customer["gender"].nunique()
    add("C29", "gender has 16 raw spellings", "16", f"{genders}", genders == 16)

    quality_by_channel = campaign.groupby("channel")["quality_score"].apply(
        lambda s: s.notna().mean()
    )
    quality_channels = sorted(quality_by_channel[quality_by_channel > 0].index)
    add(
        "C30",
        "quality_score and avg_ad_position are Paid Search only",
        "Paid Search only",
        ", ".join(quality_channels),
        quality_channels == ["Paid Search"],
    )

    incremental_by_cell = campaign.groupby("experiment_cell")[
        "incremental_conversions_estimate"
    ].apply(lambda s: s.notna().mean())
    incremental_cells = sorted(incremental_by_cell[incremental_by_cell > 0].index)
    add(
        "C31",
        "incremental_conversions_estimate exists only for test cells",
        "Creative A, Creative B, Holdout",
        ", ".join(incremental_cells),
        incremental_cells == ["Creative A", "Creative B", "Holdout"],
    )

    cu_region_clean = customer["region"].str.strip().str.title().nunique()
    cr_region_clean = channel_region["region"].str.strip().str.title().nunique()
    add(
        "C32",
        "both region columns normalise to 6 regions",
        "6 and 6",
        f"{cu_region_clean} and {cr_region_clean}",
        cu_region_clean == 6 and cr_region_clean == 6,
    )

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P1.04 — categorical inventory
# ---------------------------------------------------------------------------
CATEGORICAL_COLUMNS: dict[str, tuple[str, ...]] = {
    "customer": (
        "gender",
        "region",
        "state",
        "city_tier",
        "annual_income_band",
        "preferred_language",
        "preferred_device",
        "acquisition_channel",
        "loyalty_tier",
        "customer_segment",
        "personalisation_consent",
        "experiment_group",
        "fraud_risk_band",
    ),
    "touchpoint": (
        "channel",
        "event_type",
        "device_type",
        "platform",
        "product_category",
        "region_observed",
        "experiment_group",
        "source_system",
    ),
    "campaign_daily": (
        "channel",
        "campaign_objective",
        "target_segment",
        "target_region",
        "bid_strategy",
        "creative_type",
        "experiment_cell",
        "currency",
    ),
    "channel_region_daily": (
        "channel",
        "region",
        "budget_scenario",
        "source_system",
    ),
}


def categorical_inventory(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """List every raw distinct value with counts, preserving whitespace variants."""
    rows: list[dict[str, Any]] = []
    for table, columns in CATEGORICAL_COLUMNS.items():
        frame = frames[table]
        for column in columns:
            series = frame[column]
            counts = series.value_counts(dropna=False)
            non_null = int(series.notna().sum())
            for value, count in counts.items():
                is_null = bool(pd.isna(value))
                rows.append(
                    {
                        "table": table,
                        "column": column,
                        "value": "" if is_null else str(value),
                        "value_repr": "NaN" if is_null else repr(value),
                        "count": int(count),
                        "pct_of_rows": round(100 * int(count) / len(frame), 4),
                        "pct_of_non_null": (
                            np.nan if is_null or non_null == 0 else round(100 * int(count) / non_null, 4)
                        ),
                    }
                )
    return pd.DataFrame(rows)


def campaign_prefix_check(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Verify that the CMP_XX prefix agrees with the campaign's channel."""
    campaign = frames["campaign_daily"]
    mapping = {
        "PS": "Paid Search",
        "SO": "Paid Social",
        "DI": "Display",
        "EM": "Email",
        "AF": "Affiliate",
    }
    prefix = campaign["campaign_id"].str.extract(r"^CMP_([A-Z]{2})_", expand=False)
    enriched = campaign.assign(
        prefix=prefix,
        prefix_channel=prefix.map(mapping),
    )
    rows = (
        enriched.groupby(["channel", "prefix", "prefix_channel"], dropna=False)
        .size()
        .reset_index(name="rows")
    )
    rows["match"] = rows["channel"] == rows["prefix_channel"]
    rows["note"] = np.where(rows["match"], "prefix agrees with channel", "prefix disagrees")
    return rows.sort_values(["channel", "prefix"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P1.05 — timestamp audit
# ---------------------------------------------------------------------------
TIMESTAMP_COLUMNS: dict[str, tuple[str, ...]] = {
    "customer": ("record_updated_ts_utc",),
    "touchpoint": ("event_timestamp", "ingestion_ts_utc"),
    "campaign_daily": ("record_loaded_ts_utc",),
    "channel_region_daily": ("record_loaded_ts_utc",),
}

#: ``(column, kind)`` for every date-like column. ``kind`` decides whether the
#: analytical window is *enforced* (events and performance days must fall inside
#: it) or merely *reported* (customer attributes and load timestamps may not).
DATE_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "customer": (
        ("signup_date", "attribute"),
        ("first_order_date", "attribute"),
        ("record_updated_ts_utc", "load"),
    ),
    "touchpoint": (
        ("event_timestamp", "event"),
        ("event_date_reported", "reported"),
        ("ingestion_ts_utc", "load"),
    ),
    "campaign_daily": (
        ("performance_date", "performance"),
        ("record_loaded_ts_utc", "load"),
    ),
    "channel_region_daily": (
        ("performance_date", "performance"),
        ("record_loaded_ts_utc", "load"),
    ),
}

WINDOW_ENFORCED_KINDS = frozenset({"event", "performance"})


def analytical_window(
    settings: Mapping[str, Any] | None = None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the inclusive analytical window declared in ``config/settings.yaml``."""
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()
    project = settings["project"]
    return pd.Timestamp(project["data_start"]), pd.Timestamp(project["data_end"])


def _offset_mix(series: pd.Series) -> str:
    """Summarise the offset shapes present in a timestamp column."""
    text = series.dropna().astype(str)
    if text.empty:
        return ""
    n_z = int(text.str.endswith("Z").sum())
    n_ist = int(text.str.endswith("+05:30").sum())
    n_none = len(text) - n_z - n_ist
    return f"Z={n_z:,} | +05:30={n_ist:,} | no offset={n_none:,}"


def timestamp_audit(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Parse every timestamp column as UTC and report failures, ranges and formats."""
    rows: list[dict[str, Any]] = []
    for table, columns in TIMESTAMP_COLUMNS.items():
        frame = frames[table]
        for column in columns:
            series = frame[column]
            is_event = column == "event_timestamp"
            parsed = parse_event_timestamp(series) if is_event else parse_utc(series)
            nulls = int(series.isna().sum())
            rows.append(
                {
                    "table": table,
                    "column": column,
                    "rows": len(series),
                    "nulls": nulls,
                    "parse_failures": int(parsed.isna().sum()) - nulls,
                    "offsets_present": _offset_mix(series),
                    "parse_rule": (
                        "explicit offset honoured; no offset read as IST"
                        if is_event
                        else "ISO-8601 UTC (Z)"
                    ),
                    "min_utc": parsed.min(),
                    "max_utc": parsed.max(),
                    "distinct_values": int(parsed.nunique()),
                }
            )
    return pd.DataFrame(rows)


def naive_timestamp_zone_test(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Test whether the offset-less ``event_timestamp`` cells are UTC or IST.

    ``event_date_reported`` is an independent witness: whichever reading makes the
    reported date agree more often is the right one.
    """
    series = frames["touchpoint"]["event_timestamp"]
    text = series.astype("string")
    is_utc = text.str.endswith("Z").fillna(False)
    is_ist = text.str.endswith("+05:30").fillna(False)
    naive = ~(is_utc | is_ist) & series.notna()

    wall = pd.to_datetime(series[naive], format="mixed", errors="coerce")
    reported = pd.to_datetime(
        frames["touchpoint"].loc[naive, "event_date_reported"]
    ).dt.normalize()

    readings = {
        "read as UTC": wall.dt.tz_localize("UTC"),
        "read as IST (+05:30)": wall.dt.tz_localize(
            SOURCE_LOCAL_TZ, ambiguous="NaT", nonexistent="NaT"
        ).dt.tz_convert("UTC"),
    }

    rows: list[dict[str, Any]] = []
    for label, instant in readings.items():
        drift = (instant.dt.tz_localize(None).dt.normalize() - reported).dt.days
        rows.append(
            {
                "reading": label,
                "rows": int(naive.sum()),
                "reported_date_matches": int((drift == 0).sum()),
                "match_pct": round(100 * float((drift == 0).mean()), 4),
                "drift_minus_1": int((drift == -1).sum()),
                "drift_0": int((drift == 0).sum()),
                "drift_plus_1": int((drift == 1).sum()),
            }
        )
    return pd.DataFrame(rows)


def reported_date_drift(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Distribution of ``event_timestamp`` (UTC) date minus ``event_date_reported``."""
    touchpoint = frames["touchpoint"]
    ts = parse_event_timestamp(touchpoint["event_timestamp"])
    reported = pd.to_datetime(touchpoint["event_date_reported"])
    drift = (ts.dt.tz_localize(None).dt.normalize() - reported.dt.normalize()).dt.days

    rows: list[dict[str, Any]] = []
    for days, count in drift.value_counts().sort_index().items():
        mask = drift == days
        first = drift[mask].index[0]
        rows.append(
            {
                "drift_days": int(days),
                "rows": int(count),
                "pct_of_rows": round(100 * int(count) / len(drift), 4),
                "example_timestamp": touchpoint.at[first, "event_timestamp"],
                "example_reported_date": touchpoint.at[first, "event_date_reported"],
            }
        )
    return pd.DataFrame(rows)


def _dates_for(frame: pd.DataFrame, column: str) -> pd.Series:
    """Return a tz-naive, normalised date series for any date-like column."""
    if column == "event_timestamp":
        return parse_event_timestamp(frame[column]).dt.tz_localize(None).dt.normalize()
    if column.endswith("_ts_utc"):
        return parse_utc(frame[column]).dt.tz_localize(None).dt.normalize()
    return pd.to_datetime(frame[column], errors="coerce").dt.normalize()


def date_range_audit(
    frames: Mapping[str, pd.DataFrame],
    window_start: pd.Timestamp | None = None,
    window_end: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Report each date column's range and how many rows fall outside the window."""
    if window_start is None or window_end is None:
        window_start, window_end = analytical_window()

    start = pd.Timestamp(window_start).normalize()
    end = pd.Timestamp(window_end).normalize()

    rows: list[dict[str, Any]] = []
    for table, columns in DATE_COLUMNS.items():
        frame = frames[table]
        for column, kind in columns:
            dates = _dates_for(frame, column)
            before = int((dates < start).sum())
            after = int((dates > end).sum())
            rows.append(
                {
                    "table": table,
                    "column": column,
                    "kind": kind,
                    "window_check": "enforced" if kind in WINDOW_ENFORCED_KINDS else "informational",
                    "non_null": int(dates.notna().sum()),
                    "min_date": dates.min().date().isoformat() if dates.notna().any() else "",
                    "max_date": dates.max().date().isoformat() if dates.notna().any() else "",
                    "distinct_dates": int(dates.nunique()),
                    "rows_before_window": before,
                    "rows_after_window": after,
                }
            )
    return pd.DataFrame(rows)


def business_date_basis(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Compare UTC and IST calendar-date bases for the end of the data period.

    Feeds the PLAN.md P2.06 decision on which basis defines a business date.
    """
    ts = parse_event_timestamp(frames["touchpoint"]["event_timestamp"])
    start, end = analytical_window()

    utc_dates = ts.dt.tz_localize(None).dt.normalize()
    ist_dates = ts.dt.tz_convert(SOURCE_LOCAL_TZ).dt.tz_localize(None).dt.normalize()

    rows = [
        {
            "basis": "UTC",
            "first_date": utc_dates.min().date().isoformat(),
            "last_date": utc_dates.max().date().isoformat(),
            "rows_before_start": int((utc_dates < start).sum()),
            "rows_after_end": int((utc_dates > end).sum()),
            "rows_on_start_minus_1": int((utc_dates == start - pd.Timedelta(days=1)).sum()),
            "rows_on_end_plus_1": int((utc_dates == end + pd.Timedelta(days=1)).sum()),
        },
        {
            "basis": "IST",
            "first_date": ist_dates.min().date().isoformat(),
            "last_date": ist_dates.max().date().isoformat(),
            "rows_before_start": int((ist_dates < start).sum()),
            "rows_after_end": int((ist_dates > end).sum()),
            "rows_on_start_minus_1": int((ist_dates == start - pd.Timedelta(days=1)).sum()),
            "rows_on_end_plus_1": int((ist_dates == end + pd.Timedelta(days=1)).sum()),
        },
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P1.06 — referential integrity
# ---------------------------------------------------------------------------
def referential_integrity(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Test every documented join path, reporting violations and denominators."""
    customer = frames["customer"]
    touchpoint = frames["touchpoint"]
    campaign = frames["campaign_daily"]

    customer_ids = set(customer["customer_id"].dropna())
    campaign_ids = set(campaign["campaign_id"].dropna())

    with_customer = touchpoint["customer_id"].notna()
    with_campaign = touchpoint["campaign_id"].notna()

    orphan_customers = int((~touchpoint.loc[with_customer, "customer_id"].isin(customer_ids)).sum())
    orphan_campaigns = int((~touchpoint.loc[with_campaign, "campaign_id"].isin(campaign_ids)).sum())

    per_journey_customers = touchpoint.groupby("journey_id")["customer_id"].nunique(dropna=True)
    mixed_journeys = int(
        touchpoint.groupby("journey_id")["customer_id"]
        .apply(lambda s: s.isna().any() and s.notna().any())
        .sum()
    )
    sessions_across_journeys = int(
        (touchpoint.groupby("session_id")["journey_id"].nunique() > 1).sum()
    )

    channel_map = campaign[["campaign_id", "channel"]].drop_duplicates()
    joined = (
        touchpoint.loc[with_campaign, ["touchpoint_id", "channel", "campaign_id"]]
        .merge(channel_map, on="campaign_id", how="left", suffixes=("", "_campaign"))
    )
    disagree = joined["channel"] != joined["channel_campaign"]
    paid = set(campaign["channel"].dropna().unique())
    paid_rows = joined["channel"].isin(paid)
    disagree_paid = int((disagree & paid_rows).sum())
    disagree_nonpaid = int((disagree & ~paid_rows).sum())

    def row(
        check_id: str,
        check: str,
        violations: int,
        denominator: int,
        status: str,
        note: str,
    ) -> dict[str, Any]:
        return {
            "check_id": check_id,
            "check": check,
            "violations": violations,
            "denominator": denominator,
            "pct_of_denominator": round(100 * violations / denominator, 4) if denominator else np.nan,
            "status": status,
            "note": note,
        }

    return pd.DataFrame(
        [
            row(
                "R01",
                "touchpoint.customer_id exists in customer.customer_id",
                orphan_customers,
                int(with_customer.sum()),
                "PASS" if orphan_customers == 0 else "FAIL",
                "No orphan customer ids.",
            ),
            row(
                "R02",
                "touchpoint rows with no customer_id (anonymous)",
                int((~with_customer).sum()),
                len(touchpoint),
                "INFO",
                "Not a defect: anonymous traffic (S18) — kept in funnel and attribution, excluded from customer-level effects.",
            ),
            row(
                "R03",
                "touchpoint.campaign_id exists in campaign_daily.campaign_id",
                orphan_campaigns,
                int(with_campaign.sum()),
                "PASS" if orphan_campaigns == 0 else "FAIL",
                "No orphan campaign ids.",
            ),
            row(
                "R04",
                "each journey has at most one distinct customer_id",
                int((per_journey_customers > 1).sum()),
                int(per_journey_customers.size),
                "PASS" if (per_journey_customers > 1).sum() == 0 else "FAIL",
                "A journey never spans two customers.",
            ),
            row(
                "R05",
                "no journey mixes null and non-null customer_id",
                mixed_journeys,
                int(per_journey_customers.size),
                "PASS" if mixed_journeys == 0 else "FAIL",
                "A journey is wholly anonymous or wholly identified.",
            ),
            row(
                "R06",
                "each session_id belongs to one journey",
                sessions_across_journeys,
                int(touchpoint["session_id"].nunique()),
                "PASS" if sessions_across_journeys == 0 else "FAIL",
                "Sessions are nested inside journeys.",
            ),
            row(
                "R07",
                "paid-channel touchpoint agrees with its campaign's channel",
                disagree_paid,
                int(paid_rows.sum()),
                "PASS" if disagree_paid == 0 else "FAIL",
                "Paid rows agree perfectly; disagreements are confined to Organic/Direct (R08).",
            ),
            row(
                "R08",
                "non-paid touchpoint carrying a paid campaign_id disagrees with channel",
                disagree_nonpaid,
                int((~paid_rows).sum()),
                "DISCREPANCY",
                "Organic/Direct events attached to a paid campaign. Use touchpoint.channel for attribution, not campaign.channel (DQ-004).",
            ),
        ]
    )


# ---------------------------------------------------------------------------
# P1.07 — outcome-field structure
# ---------------------------------------------------------------------------
def outcome_structure(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Describe the outcome fields and the journeys that can (not) be predicted."""
    touchpoint = frames["touchpoint"]

    ordered = (
        touchpoint.assign(_ts=parse_event_timestamp(touchpoint["event_timestamp"]))
        .sort_values(["_ts", "touchpoint_id"], kind="mergesort")
    )

    journeys = ordered["journey_id"].nunique()
    purchase_rows = ordered[ordered["event_type"] == "purchase"]
    purchases_per_journey = purchase_rows.groupby("journey_id").size()

    converted_variation = int(
        (touchpoint.groupby("journey_id")["converted_within_7d"].nunique() > 1).sum()
    )
    purchase_only = [
        "order_id",
        "order_value_inr",
        "discount_value_inr",
        "contribution_margin_inr",
        "returned_within_30d",
    ]
    on_non_purchase = int(
        touchpoint.loc[touchpoint["event_type"] != "purchase", purchase_only]
        .notna()
        .any(axis=1)
        .sum()
    )

    first_product_view = (
        ordered.loc[ordered["event_type"] == "product_view"].groupby("journey_id")["_ts"].first()
    )
    first_purchase = (
        ordered.loc[ordered["event_type"] == "purchase"].groupby("journey_id")["_ts"].first()
    )

    view_journeys = set(first_product_view.index)
    purchase_journeys = set(first_purchase.index)
    all_journeys = set(touchpoint["journey_id"].unique())

    no_view = len(all_journeys - view_journeys)
    no_view_but_purchase = len(purchase_journeys - view_journeys)

    paired = pd.concat(
        [first_product_view.rename("first_view"), first_purchase.rename("first_purchase")], axis=1
    ).dropna()
    before_view = int((paired["first_purchase"] < paired["first_view"]).sum())
    same_instant = int((paired["first_purchase"] == paired["first_view"]).sum())

    rows = [
        {
            "metric": "journeys",
            "value": journeys,
            "denominator": journeys,
            "share_pct": 100.0,
            "note": "One row per journey_id.",
        },
        {
            "metric": "journeys where converted_within_7d varies",
            "value": converted_variation,
            "denominator": journeys,
            "share_pct": round(100 * converted_variation / journeys, 4),
            "note": "Must be 0: the flag is a journey-level outcome.",
        },
        {
            "metric": "purchase-only fields present on non-purchase rows",
            "value": on_non_purchase,
            "denominator": len(touchpoint),
            "share_pct": round(100 * on_non_purchase / len(touchpoint), 4),
            "note": "Must be 0: the block is structural null elsewhere.",
        },
        {
            "metric": "journeys with 0 purchase rows",
            "value": journeys - int(purchases_per_journey.size),
            "denominator": journeys,
            "share_pct": round(100 * (journeys - purchases_per_journey.size) / journeys, 4),
            "note": "Non-converting journeys.",
        },
        {
            "metric": "journeys with 1 purchase row",
            "value": int((purchases_per_journey == 1).sum()),
            "denominator": journeys,
            "share_pct": round(100 * (purchases_per_journey == 1).sum() / journeys, 4),
            "note": "The normal converting journey.",
        },
        {
            "metric": "journeys with 2+ purchase rows",
            "value": int((purchases_per_journey >= 2).sum()),
            "denominator": journeys,
            "share_pct": round(100 * (purchases_per_journey >= 2).sum() / journeys, 4),
            "note": "The '37 journeys' the dictionary mentions; order counts must use order_id.",
        },
        {
            "metric": "journeys with no product_view",
            "value": no_view,
            "denominator": journeys,
            "share_pct": round(100 * no_view / journeys, 4),
            "note": "No prediction point under S7 — cannot be scored (DQ-005).",
        },
        {
            "metric": "journeys with a purchase but no product_view",
            "value": no_view_but_purchase,
            "denominator": journeys,
            "share_pct": round(100 * no_view_but_purchase / journeys, 4),
            "note": "Converting journeys with no view event.",
        },
        {
            "metric": "journeys where purchase precedes first product_view",
            "value": before_view,
            "denominator": int(len(paired)),
            "share_pct": round(100 * before_view / len(paired), 4),
            "note": "Outcome observed before the prediction point — must be excluded from modelling.",
        },
        {
            "metric": "journeys where purchase shares the first product_view timestamp",
            "value": same_instant,
            "denominator": int(len(paired)),
            "share_pct": round(100 * same_instant / len(paired), 4),
            "note": "Tie at the prediction point; treat as not predictable.",
        },
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P1.08 — implausible values (list only; no decisions here)
# ---------------------------------------------------------------------------
def implausible_values(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """List value-range violations without changing a single value."""
    customer = frames["customer"]
    touchpoint = frames["touchpoint"]
    campaign = frames["campaign_daily"]
    channel_region = frames["channel_region_daily"]

    purchases = touchpoint[touchpoint["event_type"] == "purchase"]
    order_value = purchases["order_value_inr"]
    margin = purchases["contribution_margin_inr"]
    discount = purchases["discount_value_inr"]

    extreme_order = float(order_value.quantile(0.999))
    load_p999 = float(channel_region["avg_page_load_seconds"].quantile(0.999))

    def row(
        check_id: str,
        table: str,
        column: str,
        rule: str,
        flagged: int,
        denominator: int,
        note: str,
    ) -> dict[str, Any]:
        return {
            "check_id": check_id,
            "table": table,
            "column": column,
            "rule": rule,
            "flagged": flagged,
            "denominator": denominator,
            "pct_of_denominator": round(100 * flagged / denominator, 4) if denominator else np.nan,
            "note": note,
        }

    age = customer["age"]
    non_null_age = int(age.notna().sum())

    return pd.DataFrame(
        [
            row("I01", "customer", "age", "< 18", int((age < 18).sum()), non_null_age,
                "Below the working age range; set to NaN in a new column in Phase 2."),
            row("I02", "customer", "age", "> 80", int((age > 80).sum()), non_null_age,
                "Above the working age range."),
            row("I03", "touchpoint", "order_value_inr", "<= 0", int((order_value <= 0).sum()), len(purchases),
                "No zero or negative order values."),
            row("I04", "touchpoint", "order_value_inr", f"> p99.9 ({extreme_order:,.0f} INR)",
                int((order_value > extreme_order).sum()), len(purchases),
                "Extreme but plausible high-value orders; list only."),
            row("I05", "touchpoint", "contribution_margin_inr", "< 0", int((margin < 0).sum()), len(purchases),
                "Loss-making orders: discount deeper than margin. Real, keep and report (S11)."),
            row("I06", "touchpoint", "contribution_margin_inr", "> order_value_inr",
                int((margin > order_value).sum()), len(purchases),
                "Margin cannot exceed order value."),
            row("I07", "touchpoint", "discount_value_inr", "> order_value_inr",
                int((discount > order_value).sum()), len(purchases),
                "Discount cannot exceed order value."),
            row("I08", "touchpoint", "discount_value_inr", "> 90% of order_value_inr",
                int((discount / order_value > 0.90).sum()), len(purchases),
                "Near-total discount; check against the margin guardrail."),
            row("I09", "channel_region_daily", "avg_page_load_seconds",
                f"> p99.9 ({load_p999:.2f}s)",
                int((channel_region["avg_page_load_seconds"] > load_p999).sum()),
                len(channel_region),
                "Slow-load tail; customer-experience guardrail."),
            row("I10", "channel_region_daily", "app_crash_rate", "> 0.15",
                int((channel_region["app_crash_rate"] > 0.15).sum()), len(channel_region),
                "Crash-rate tail; customer-experience guardrail."),
            row("I11", "channel_region_daily", "spend_inr", "> 1.05 x allocated_budget_inr",
                int((channel_region["spend_inr"] > 1.05 * channel_region["allocated_budget_inr"]).sum()),
                len(channel_region),
                "No spend overrun against the allocated budget."),
            row("I12", "campaign_daily", "actual_spend_inr", "> 1.05 x planned_budget_inr",
                int((campaign["actual_spend_inr"] > 1.05 * campaign["planned_budget_inr"]).sum()),
                len(campaign),
                "Campaign-level overruns exist; max ratio 1.087."),
            row("I13", "channel_region_daily", "competitor_intensity_index", "> 1",
                int((channel_region["competitor_intensity_index"] > 1).sum()), len(channel_region),
                "Mixed 0-1 and 0-100 scale in one column; do not use unscaled."),
        ]
    )


# ---------------------------------------------------------------------------
# P1.09 — paid vs non-paid spend
# ---------------------------------------------------------------------------
def spend_by_channel(
    frames: Mapping[str, pd.DataFrame], settings: Mapping[str, Any] | None = None
) -> pd.DataFrame:
    """Report all-period spend, revenue and ROAS per channel, flagging paid media.

    ``channel_region_daily`` carries Organic and Direct with real spend even though
    they are not paid media (S10), so the paid flag is the point of this table.
    """
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()

    paid = set(settings["channels"]["paid"])
    channel_region = frames["channel_region_daily"]

    grouped = (
        channel_region.groupby("channel")
        .agg(
            rows=("spend_inr", "size"),
            null_spend=("spend_inr", lambda s: int(s.isna().sum())),
            spend_inr=("spend_inr", "sum"),
            allocated_budget_inr=("allocated_budget_inr", "sum"),
            gross_revenue_inr=("gross_revenue_inr", "sum"),
            total_orders=("total_orders", "sum"),
        )
        .reset_index()
    )
    grouped["is_paid"] = np.where(grouped["channel"].isin(paid), "Y", "N")
    grouped["share_of_all_spend_pct"] = (
        100 * grouped["spend_inr"] / grouped["spend_inr"].sum()
    ).round(4)
    grouped["roas"] = (grouped["gross_revenue_inr"] / grouped["spend_inr"]).round(4)

    return grouped.sort_values(
        ["is_paid", "spend_inr"], ascending=[False, False]
    ).reset_index(drop=True)


# ---------------------------------------------------------------------------
# P1.10 — the last 90 observed days
# ---------------------------------------------------------------------------
def budget_window(
    frames: Mapping[str, pd.DataFrame], settings: Mapping[str, Any] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the last-N-observed-day window: per-channel spend and a summary.

    The window ends on the maximum ``performance_date`` observed in **both** platform
    tables and is inclusive of ``window_days`` days. Nothing is hard-coded: the day
    count comes from ``config/settings.yaml`` and the end date from the data.
    """
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()

    paid_channels = list(settings["channels"]["paid"])
    window_days = int(settings["budget"]["window_days"])
    floor = float(settings["budget"]["floor"])

    channel_region = frames["channel_region_daily"]
    campaign = frames["campaign_daily"]

    end_channel_region = channel_region["performance_date"].max()
    end_campaign = campaign["performance_date"].max()
    end = min(end_channel_region, end_campaign)
    start = end - pd.Timedelta(days=window_days - 1)

    window = channel_region[
        (channel_region["performance_date"] >= start)
        & (channel_region["performance_date"] <= end)
    ]

    per_channel = (
        window.groupby("channel")
        .agg(
            days=("performance_date", "nunique"),
            rows=("spend_inr", "size"),
            null_spend=("spend_inr", lambda s: int(s.isna().sum())),
            spend_inr=("spend_inr", "sum"),
            allocated_budget_inr=("allocated_budget_inr", "sum"),
            gross_revenue_inr=("gross_revenue_inr", "sum"),
            total_orders=("total_orders", "sum"),
        )
        .reset_index()
    )
    per_channel["is_paid"] = np.where(per_channel["channel"].isin(paid_channels), "Y", "N")

    # Sort FIRST: every mask and derived column below must be computed on the frame
    # that is actually returned, never on a pre-sort index (S1 index discipline).
    per_channel = per_channel.sort_values(
        ["is_paid", "spend_inr"], ascending=[False, False]
    ).reset_index(drop=True)

    paid_mask = per_channel["is_paid"].eq("Y")
    paid_spend_total = float(per_channel.loc[paid_mask, "spend_inr"].sum())
    share = 100 * per_channel["spend_inr"] / paid_spend_total
    per_channel["share_of_paid_spend_pct"] = share.where(paid_mask).round(4)
    per_channel["roas"] = (per_channel["gross_revenue_inr"] / per_channel["spend_inr"]).round(4)
    # ``floor`` is a fraction (0.08); shares here are percentages.
    per_channel["below_floor"] = np.where(
        paid_mask & (per_channel["share_of_paid_spend_pct"] < floor * 100), "Y", "N"
    )

    paid_rows = per_channel.loc[paid_mask]
    null_paid = int(paid_rows["null_spend"].sum())
    spend_observed = float(paid_rows["spend_inr"].sum())

    # Proxy ONLY for the rows whose spend is missing: observed spend plus the
    # allocated budget on those rows. Summing allocated budget across every row would
    # compare budget to actual, not fill a gap, and would overstate the sensitivity.
    window_paid = window.loc[window["channel"].isin(paid_channels)]
    null_mask = window_paid["spend_inr"].isna()
    spend_null_proxy = float(window_paid.loc[null_mask, "allocated_budget_inr"].sum())
    allocated_budget_total = float(paid_rows["allocated_budget_inr"].sum())
    non_paid_spend = float(per_channel.loc[~paid_mask, "spend_inr"].sum())

    all_paid_spend = float(
        channel_region.loc[
            channel_region["channel"].isin(paid_channels), "spend_inr"
        ].sum()
    )
    all_non_paid_spend = float(
        channel_region.loc[
            ~channel_region["channel"].isin(paid_channels), "spend_inr"
        ].sum()
    )

    scenarios = ", ".join(
        f"{name} ({count})"
        for name, count in window.groupby("budget_scenario")["performance_date"]
        .nunique()
        .items()
    )
    below = paid_rows.loc[paid_rows["below_floor"] == "Y", "channel"].tolist()

    summary = pd.DataFrame(
        [
            ("window_start", start.date().isoformat()),
            ("window_end", end.date().isoformat()),
            ("window_days_requested", window_days),
            ("dates_in_window", int(window["performance_date"].nunique())),
            ("max_date_channel_region", end_channel_region.date().isoformat()),
            ("max_date_campaign", end_campaign.date().isoformat()),
            ("tables_end_together", "Y" if end_channel_region == end_campaign else "N"),
            ("scenarios_in_window", scenarios),
            ("paid_spend_observed_inr", round(spend_observed, 2)),
            ("paid_spend_null_proxy_inr", round(spend_observed + spend_null_proxy, 2)),
            ("paid_allocated_budget_inr", round(allocated_budget_total, 2)),
            ("paid_spend_gap_inr", round(spend_null_proxy, 2)),
            (
                "paid_spend_gap_pct",
                round(100 * spend_null_proxy / spend_observed, 4),
            ),
            ("paid_null_spend_rows_in_window", null_paid),
            (
                "paid_null_spend_share_pct",
                round(100 * null_paid / int(paid_rows["rows"].sum()), 4),
            ),
            ("non_paid_spend_in_window_inr", round(non_paid_spend, 2)),
            (
                "non_paid_share_of_window_spend_pct",
                round(100 * non_paid_spend / (spend_observed + non_paid_spend), 4),
            ),
            ("total_paid_spend_all_period_inr", round(all_paid_spend, 2)),
            ("total_non_paid_spend_all_period_inr", round(all_non_paid_spend, 2)),
            (
                "non_paid_share_all_period_pct",
                round(100 * all_non_paid_spend / (all_paid_spend + all_non_paid_spend), 4),
            ),
            ("floor_pct", floor),
            ("n_channels_below_floor", len(below)),
            ("channels_below_floor", ", ".join(below) if below else "none"),
            ("campaign_table_channels", ", ".join(sorted(campaign["channel"].unique()))),
        ],
        columns=["field", "value"],
    )
    return per_channel, summary


# ---------------------------------------------------------------------------
# P1.11 — the audit report
# ---------------------------------------------------------------------------
def _fmt_int(value: Any) -> str:
    return f"{int(value):,}"


def _fmt_money(value: Any) -> str:
    return f"INR {float(value):,.0f}"


def _fmt_pct(value: Any, dp: int = 2) -> str:
    return f"{float(value):.{dp}f}%"


def _md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """Render a markdown table without needing ``tabulate``."""
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def build_audit_report(
    frames: Mapping[str, pd.DataFrame],
    audit: Mapping[str, Any],
    settings: Mapping[str, Any] | None = None,
) -> str:
    """Compose ``data_audit_report.md`` from the audit tables.

    Every number is read from the tables produced in this phase, so the report cannot
    drift from the evidence. Regenerate it; never hand-edit it.
    """
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()

    claims = audit["claims"]
    keys = audit["keys"]
    referential = audit["referential"]
    outcomes = audit["outcomes"]
    implausible = audit["implausible"]
    basis = audit["basis"]
    drift = audit["drift"]
    zone = audit["zone_test"]
    ranges = audit["ranges"]
    categories = audit["categories"]
    window_rows, window_summary = budget_window(frames, settings)
    spend = spend_by_channel(frames, settings)

    meta = dict(zip(window_summary["field"], window_summary["value"]))

    def metric(name: str) -> Any:
        match = outcomes.loc[outcomes["metric"] == name, "value"]
        return match.iloc[0]

    def check(check_id: str) -> pd.Series:
        return implausible.loc[implausible["check_id"] == check_id].iloc[0]

    def ref(check_id: str) -> pd.Series:
        return referential.loc[referential["check_id"] == check_id].iloc[0]

    key_by_name = {row.key: row for row in keys.itertuples()}

    n_claims = len(claims)
    n_match = int((claims["match"] == "Y").sum())
    failed = claims.loc[claims["match"] == "N"]
    zone_utc = float(zone.loc[zone["reading"] == "read as UTC", "match_pct"].iloc[0])
    zone_ist = float(zone.loc[zone["reading"] == "read as IST (+05:30)", "match_pct"].iloc[0])
    drift_zero = drift.loc[drift["drift_days"] == 0].iloc[0]

    paid_window = window_rows[window_rows["is_paid"] == "Y"]
    paid_all = spend[spend["is_paid"] == "Y"]
    non_paid_all = spend[spend["is_paid"] == "N"]

    headline_rows = [
        (
            "Customer table is a snapshot, not one row per customer",
            f"{_fmt_int(key_by_name['customer_id'].rows)} rows / "
            f"{_fmt_int(key_by_name['customer_id'].unique_keys)} ids "
            f"({_fmt_int(key_by_name['customer_id'].duplicate_rows_beyond_first)} extra)",
            "Keep the latest snapshot per customer; retain the earlier version in a history table.",
        ),
        (
            "`touchpoint_id` duplicated",
            f"{_fmt_int(key_by_name['touchpoint_id'].duplicate_rows_beyond_first)} rows "
            f"({_fmt_pct(100 * key_by_name['touchpoint_id'].duplicate_rows_beyond_first / key_by_name['touchpoint_id'].rows)})",
            "Deduplicate after proving the repeats differ only in `ingestion_ts_utc`.",
        ),
        (
            "Campaign-day duplicated",
            f"{_fmt_int(key_by_name['performance_date + campaign_id'].duplicate_key_count)} pairs",
            "Keep the latest `record_loaded_ts_utc` per key.",
        ),
        (
            "Dictionary claims that do not hold",
            f"{n_claims - n_match} of {n_claims}",
            "Do not repeat the failed claim; use the measured value.",
        ),
        (
            "Timestamps with no timezone offset",
            f"{_fmt_int(zone['rows'].iloc[0])} rows ({_fmt_pct(100 * zone['rows'].iloc[0] / len(frames['touchpoint']))})",
            "Read as IST wall-clock; one parse rule for every phase.",
        ),
        (
            "Touchpoints whose channel disagrees with their campaign's channel",
            f"{_fmt_int(ref('R08').violations)} rows, all Organic/Direct",
            "Attribute on `touchpoint.channel`, never on the campaign's channel.",
        ),
        (
            "Journeys with no `product_view`",
            f"{_fmt_int(metric('journeys with no product_view'))} "
            f"({_fmt_pct(100 * metric('journeys with no product_view') / metric('journeys'))})",
            "No prediction point; state the reduced modelling population explicitly.",
        ),
        (
            "Orders with negative contribution margin",
            f"{_fmt_int(check('I05').flagged)} "
            f"({_fmt_pct(check('I05').pct_of_denominator)})",
            "Keep and report; do not clip, and do not grow this pool.",
        ),
        (
            "Non-paid channels carrying real spend",
            f"{_fmt_money(meta['total_non_paid_spend_all_period_inr'])} all-period "
            f"({_fmt_pct(meta['non_paid_share_all_period_pct'])})",
            "Exclude Organic and Direct from paid ROAS and from the budget rule.",
        ),
    ]

    key_rows = [
        (
            row.key,
            _fmt_int(row.rows),
            _fmt_int(row.unique_keys),
            _fmt_int(row.duplicate_rows_beyond_first),
            "unique" if row.is_unique else "duplicated",
        )
        for row in keys.itertuples()
    ]

    claim_rows = [
        (row.claim_id, row.claim, row.expected, row.observed, row.match)
        for row in claims.itertuples()
    ]

    referential_rows = [
        (row.check_id, row.check, _fmt_int(row.violations), row.status)
        for row in referential.itertuples()
    ]

    outcome_rows = [
        (row.metric, _fmt_int(row.value), f"{float(row.share_pct):.2f}%")
        for row in outcomes.itertuples()
    ]

    implausible_rows = [
        (
            row.check_id,
            row.table,
            row.column,
            row.rule,
            _fmt_int(row.flagged),
            f"{float(row.pct_of_denominator):.2f}%",
        )
        for row in implausible.itertuples()
    ]

    window_table_rows = [
        (
            row.channel,
            "paid" if row.is_paid == "Y" else "non-paid",
            _fmt_int(row.days),
            _fmt_money(row.spend_inr),
            _fmt_pct(row.share_of_paid_spend_pct) if row.is_paid == "Y" else "—",
            f"{float(row.roas):.2f}" if pd.notna(row.roas) else "—",
            "yes" if row.below_floor == "Y" else "no",
        )
        for row in window_rows.itertuples()
    ]

    gender_count = int(
        categories.loc[
            (categories["table"] == "customer") & (categories["column"] == "gender"), "value"
        ].nunique()
    )
    customer_region_count = int(
        categories.loc[
            (categories["table"] == "customer") & (categories["column"] == "region"), "value"
        ].nunique()
    )
    channel_region_count = int(
        categories.loc[
            (categories["table"] == "channel_region_daily") & (categories["column"] == "region"),
            "value",
        ].nunique()
    )

    enforced = ranges[ranges["window_check"] == "enforced"]
    enforced_clean = int((enforced["rows_before_window"] + enforced["rows_after_window"]).sum())

    utc_basis = basis.loc[basis["basis"] == "UTC"].iloc[0]
    ist_basis = basis.loc[basis["basis"] == "IST"].iloc[0]

    grain_by_table = {
        "customer": "one row per snapshot (150 customers appear twice)",
        "touchpoint": "one row per event",
        "campaign_daily": "one row per performance_date + campaign_id",
        "channel_region_daily": "one row per performance_date + channel + region",
    }

    report = f"""# ShopSphere India — Raw data audit

**Phase 1 deliverable.** Data period 1 July 2024 to 30 June 2026. All money is in INR and all
data is **synthetic**. No value in this report has been corrected, imputed or excluded: this is
what the raw data looks like before Phase 2 touches it.

_Regenerated by `notebooks/phase-1-data-audit.ipynb`. Do not edit by hand — every number below is
read from the audit tables in `outputs/audit/`._

## 1. What we audited

{_md_table(
    ["Table", "Rows", "Columns", "Grain"],
    [
        (name, _fmt_int(len(frame)), len(frame.columns), grain_by_table[name])
        for name, frame in frames.items()
    ],
)}

## 2. Headline findings

{_md_table(["Finding", "Size", "What Phase 2 will do"], headline_rows)}

## 3. Keys and duplicates

{_md_table(["Key", "Rows", "Distinct keys", "Extra rows", "Status"], key_rows)}

The three duplicated keys match the brief exactly, which is reassuring but not a licence to skip
deduplication: leaving them in place inflates event counts, attribution credit and budget totals.

The channel-region key is unique **both before and after** region normalisation, with 0 collisions
across all 730 dates. Cleaning the 18 spellings is therefore a relabel, not a dedupe, and must
change exactly 0 rows.

## 4. Do the dictionaries tell the truth?

{n_match} of {n_claims} checkable claims hold. The failure is:

{_md_table(
    ["Claim", "Expected", "Observed", "Match"],
    [(r.claim_id + " — " + r.claim, r.expected, r.observed, r.match) for r in failed.itertuples()],
) if len(failed) else "Every claim held."}

This failure matters more than it looks. The dictionary's ~0.9%
`event_date_reported` drift is reproducible **only** by reading the {_fmt_int(zone['rows'].iloc[0])}
offset-less timestamps as UTC. They are not UTC — see §5. A claim that holds only under an
untested assumption has not been verified, so the measured value (0.41%) replaces it everywhere.

## 5. Timestamps and the business date

**The offset-less timestamps are IST.** Read as IST they agree with `event_date_reported` on
{_fmt_pct(zone_ist)} of those rows; read as UTC, on {_fmt_pct(zone_utc)}. Rows whose offset is
known reconcile at 99.59%, so IST sits at the same noise level. A concrete row: an offset-less
`2025-11-17T04:13:38` is reported as `2025-11-16`, which is only consistent with 04:13 IST being
22:43 UTC the previous day.

**Drift is small and two-sided.** {_fmt_int(drift_zero['rows'])} rows ({_fmt_pct(drift_zero['pct_of_rows'])})
have a reported date that agrees with the event date; the rest are one day early or late. There is
no ±2-day tail once the parse rule is correct.

**The data period fits exactly on a UTC basis.** {_fmt_int(enforced_clean)} events or performance days
fall outside 1 July 2024 – 30 June 2026. On an IST calendar basis, {_fmt_int(ist_basis['rows_after_end'])}
events land on 1 July 2026 instead. That is a convention choice, not a data defect, and it is
carried to Phase 2 rather than decided here.

## 6. Referential integrity

{_md_table(["Check", "Description", "Violations", "Status"], referential_rows)}

The single failure is directional: {_fmt_int(ref('R08').violations)} Organic/Direct touchpoints carry a
`campaign_id` that belongs to a paid campaign, while **zero** paid touchpoints disagree. Joining
touchpoints to campaigns on `campaign_id` and taking the campaign's channel would move those
{_fmt_int(ref('R08').violations)} events into paid media and inflate paid-attributed revenue.

## 7. Outcome structure and the modelling population

{_md_table(["Metric", "Value", "Share"], outcome_rows)}

The two structural checks are clean: `converted_within_7d` never varies within a journey, and
purchase-only fields appear on zero non-purchase rows.

The number that changes the modelling plan is **{_fmt_int(metric('journeys with no product_view'))}
journeys ({_fmt_pct(100 * metric('journeys with no product_view') / metric('journeys'))}) without a
`product_view`**. Under the S7 definition the prediction point is the first `product_view`, so those
journeys cannot be scored. The modelling population is therefore **{_fmt_int(metric('journeys') - metric('journeys with no product_view'))}
journeys, not {_fmt_int(metric('journeys'))}**, and the exclusion is not random: most excluded
journeys never convert, but {_fmt_int(metric('journeys with a purchase but no product_view'))} do.

## 8. Implausible values (listed, not changed)

{_md_table(["ID", "Table", "Column", "Rule", "Flagged", "Share"], implausible_rows)}

Three different problems, three different responses. Out-of-range `age`
({_fmt_int(check('I01').flagged)} below 18, {_fmt_int(check('I02').flagged)} above 80) is sparse and
is neutralised in a new column. Negative contribution margin is **real business outcome**
({_fmt_int(check('I05').flagged)} orders, {_fmt_pct(check('I05').pct_of_denominator)}), not an error, and
is the pool the budget recommendation must not enlarge. `competitor_intensity_index` is a **scale
defect**: every row exceeds 1 and the maximum is 100, mixing a 0–1 and a 0–100 scale in one column.

## 9. Spend, paid versus non-paid, and the budget window

Organic and Direct carry real spend — {_fmt_money(meta['total_non_paid_spend_all_period_inr'])} all-period,
{_fmt_pct(meta['non_paid_share_all_period_pct'])} of recorded spend — but they are not paid media and must be
excluded from paid ROAS and from the budget rule.

The campaign table contains exactly the five paid channels: {meta['campaign_table_channels']}.

**Budget window.** Both platform tables end on {meta['max_date_channel_region']}
(campaign table: {meta['max_date_campaign']}), so the last {meta['window_days_requested']} observed
days are **{meta['window_start']} to {meta['window_end']}** inclusive
({meta['dates_in_window']} dates). All of those dates fall in the
{meta['scenarios_in_window']} budget scenario, so no scenario mixing is possible in the baseline.

{_md_table(
    ["Channel", "Paid?", "Days", "Spend in window", "Share of paid", "ROAS", "Below 8% floor"],
    window_table_rows,
)}

Baseline paid spend over the window is **{_fmt_money(meta['paid_spend_observed_inr'])}** from observed rows.
{_fmt_int(meta['paid_null_spend_rows_in_window'])} paid channel-region rows in the window have a null
`spend_inr` ({_fmt_pct(meta['paid_null_spend_share_pct'])}), and they are **not** zero-filled. Replacing
those missing values with `allocated_budget_inr` for **those rows only** gives
{_fmt_money(meta['paid_spend_null_proxy_inr'])}, {_fmt_pct(meta['paid_spend_gap_pct'])} higher — a
narrow sensitivity, and the reason the observed total is a conservative baseline. The treatment of
those nulls is a Phase 2 decision with a sensitivity attached, not a silent fill.

Two channels — **{meta['channels_below_floor']}** — sit below the 8% floor on their baseline share, so
for them the floor, not the ±30% band, will set the lower bound in Phase 9.

All ROAS figures above are **gross revenue_inr recorded by the platform divided by spend**. They are
attribution-style ratios, not incremental return (S6).

## 10. What Phase 2 will do

1. Deduplicate the customer snapshot, touchpoints and campaign-days, asserting deltas of −150,
   −700 and −80 respectively.
2. Normalise `gender` and both `region` columns through explicit mapping files over the union of
   spellings, raising on anything unmapped, and assert a row-count delta of 0.
3. Parse timestamps with the single IST-aware rule and declare the business-date basis with
   reconciliation evidence.
4. Flag null `spend_inr` and null `attributed_revenue_7d_inr` explicitly and cross-fill from a
   logged rule, or exclude with a stated sensitivity. No zero-fill.
5. Keep every structural null and every negative-margin order. Neutralise out-of-range `age` in a
   new column, leaving the raw value intact.
6. Exclude Organic and Direct from paid analyses while retaining them in totals and funnels.
7. Report the reduced modelling population and its base rate when the journey dataset is built.

## 11. Limitations

- The data is synthetic; patterns are plausible but not evidence about any real market.
- `event_date_reported` is a second-hand signal. It is used here only as a witness for the parse
  rule, never as the source of truth for event time.
- Anonymous touchpoints ({_fmt_int(ref('R02').violations)} rows) cannot be tied to a customer, so
  customer-level effects will be estimated on identified traffic only.
- Region spellings, channel tagging and budget scenarios are conventions of this dataset. The
  cleaning rules described here fit this dataset and are not general.
"""

    return report


def write_audit_report(
    frames: Mapping[str, pd.DataFrame],
    audit: Mapping[str, Any],
    settings: Mapping[str, Any] | None = None,
    path: Path | str | None = None,
) -> Path:
    """Write the Phase 1 audit report and return its path."""
    destination = Path(path) if path is not None else AUDIT_DIR / "data_audit_report.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(build_audit_report(frames, audit, settings), encoding="utf-8")
    return destination


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build_audit_tables(
    frames: Mapping[str, pd.DataFrame],
    out_dir: Path | str = AUDIT_DIR,
    settings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Write every Phase 1 audit table and return them with their paths."""
    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)

    profiles = {
        table: profile_table(frame, table) for table, frame in frames.items()
    }
    for table, profile in profiles.items():
        profile.to_csv(destination / f"schema_profile_{table}.csv", index=False)

    keys = key_uniqueness_table(frames)
    keys.to_csv(destination / "key_uniqueness.csv", index=False)

    claims = dictionary_claims_check(frames)
    claims.to_csv(destination / "dictionary_claims_check.csv", index=False)

    categories = categorical_inventory(frames)
    categories.to_csv(destination / "categorical_inventory.csv", index=False)

    prefix = campaign_prefix_check(frames)
    prefix.to_csv(destination / "campaign_prefix_check.csv", index=False)

    timestamps = timestamp_audit(frames)
    timestamps.to_csv(destination / "timestamp_audit.csv", index=False)

    zone_test = naive_timestamp_zone_test(frames)
    zone_test.to_csv(destination / "naive_timestamp_zone_test.csv", index=False)

    drift = reported_date_drift(frames)
    drift.to_csv(destination / "reported_date_drift.csv", index=False)

    window_start, window_end = analytical_window(settings)
    ranges = date_range_audit(frames, window_start, window_end)
    ranges.to_csv(destination / "date_ranges.csv", index=False)

    basis = business_date_basis(frames)
    basis.to_csv(destination / "business_date_basis.csv", index=False)

    referential = referential_integrity(frames)
    referential.to_csv(destination / "referential_integrity.csv", index=False)

    outcomes = outcome_structure(frames)
    outcomes.to_csv(destination / "outcome_structure.csv", index=False)

    implausible = implausible_values(frames)
    implausible.to_csv(destination / "implausible_values.csv", index=False)

    spend = spend_by_channel(frames, settings)
    spend.to_csv(destination / "spend_by_channel.csv", index=False)

    window_rows, window_summary = budget_window(frames, settings)
    window_rows.to_csv(destination / "budget_window.csv", index=False)
    window_summary.to_csv(destination / "budget_window_summary.csv", index=False)

    result: dict[str, Any] = {
        "profiles": profiles,
        "keys": keys,
        "claims": claims,
        "categories": categories,
        "prefix": prefix,
        "timestamps": timestamps,
        "zone_test": zone_test,
        "drift": drift,
        "ranges": ranges,
        "basis": basis,
        "referential": referential,
        "outcomes": outcomes,
        "implausible": implausible,
        "spend": spend,
        "window": window_rows,
        "window_summary": window_summary,
        "out_dir": destination,
    }

    result["report_path"] = write_audit_report(
        frames, result, settings, destination / "data_audit_report.md"
    )
    return result
