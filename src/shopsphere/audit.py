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

    ts = pd.to_datetime(touchpoint["event_timestamp"], utc=True, format="mixed", errors="coerce")
    reported = pd.to_datetime(touchpoint["event_date_reported"])
    drift_mask = ts.dt.tz_localize(None).dt.normalize() != reported.dt.normalize()
    drift_pct = 100 * drift_mask.mean()
    add(
        "C26",
        "event_date_reported differs from event_timestamp on ~0.9% of rows",
        "~0.9%",
        f"{drift_pct:.2f}%",
        round(drift_pct, 1) == 0.9,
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
# Orchestration
# ---------------------------------------------------------------------------
def build_audit_tables(
    frames: Mapping[str, pd.DataFrame], out_dir: Path | str = AUDIT_DIR
) -> dict[str, Any]:
    """Write all P1.01–P1.04 audit tables and return them with their paths."""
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

    return {
        "profiles": profiles,
        "keys": keys,
        "claims": claims,
        "categories": categories,
        "prefix": prefix,
        "out_dir": destination,
    }
