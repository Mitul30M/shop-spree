"""Modelling dataset and leakage design (PLAN.md P6.01–P6.06).

The rule that governs this module: **every feature must be knowable at the prediction
point**. The prediction point is the journey's first ``product_view``, so a feature built
from any later event — or from the customer snapshot refreshed in mid-2026 — is leakage.

Three things are deliberately built here and nowhere else:

* :func:`prediction_points` fixes the timestamp and the tie-break;
* :func:`model_table` builds features strictly from events at or before that timestamp;
* :func:`feature_catalogue` records a decision for every candidate column, so an excluded
  feature is excluded on the record rather than by omission.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.frozen import FrozenEstimator
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

# Metric formulas live in ``shopsphere.metrics`` (AGENTS.md §4.5). They are re-exported here
# so callers can keep importing them from the module that uses them.
from shopsphere.metrics import (  # noqa: F401  (re-export)
    classification_metrics,
    expected_calibration_error,
    reliability_table,
    wilson_interval,
)

SEED = 42


# ---------------------------------------------------------------------------
# P6.01 — the prediction point
# ---------------------------------------------------------------------------
def prediction_points(touchpoint: pd.DataFrame) -> pd.DataFrame:
    """First ``product_view`` per journey, ordered by timestamp then ``touchpoint_id``."""
    ordered = touchpoint.sort_values(["event_ts_utc", "touchpoint_id"], kind="mergesort")
    views = ordered.loc[ordered["event_type"] == "product_view"]
    first = views.drop_duplicates("journey_id", keep="first").set_index("journey_id")

    first_event = ordered.drop_duplicates("journey_id", keep="first").set_index("journey_id")

    out = pd.DataFrame(index=first.index)
    out["prediction_ts"] = first["event_ts_utc"]
    out["prediction_touchpoint_id"] = first["touchpoint_id"]
    out["prediction_date"] = first["business_date"]
    out["product_category"] = first["product_category"]
    out["device_type"] = first["device_type"]
    out["platform"] = first["platform"]
    out["region_observed"] = first["region_observed"]
    out["customer_id"] = first["customer_id"]
    out["first_event_ts"] = first_event["event_ts_utc"]
    out["first_touch_channel"] = first_event["channel"]
    out["hour_ist"] = first["event_ts_ist"].dt.hour
    out["dow_ist"] = first["event_ts_ist"].dt.day_of_week
    out["is_weekend"] = (out["dow_ist"] >= 5).astype(int)
    out.index.name = "journey_id"
    return out.reset_index()


# ---------------------------------------------------------------------------
# P6.02 — eligibility
# ---------------------------------------------------------------------------
def eligibility_table(prediction: pd.DataFrame, journey: pd.DataFrame) -> pd.DataFrame:
    """Mark journeys that can be scored, and report what exclusion costs.

    A journey is eligible when it has a ``product_view`` **and** no purchase at or before
    that point. The second condition matters: if the outcome is already observed when the
    prediction is made, the row is unlearnable.
    """
    purchases = journey.set_index("journey_id")["converted_within_7d"]

    flags = journey[["journey_id", "converted_within_7d"]].copy()
    flags["has_product_view"] = flags["journey_id"].isin(prediction["journey_id"])

    purchase_before = _purchase_before_point(prediction, journey)
    flags["purchase_at_or_before_point"] = flags["journey_id"].isin(purchase_before)

    flags["eligible"] = flags["has_product_view"] & ~flags["purchase_at_or_before_point"]
    flags["exclusion_reason"] = np.select(
        [
            ~flags["has_product_view"],
            flags["purchase_at_or_before_point"],
        ],
        ["no product_view (no prediction point)", "purchase at or before the prediction point"],
        default="",
    )
    return flags


def _purchase_before_point(prediction: pd.DataFrame, journey: pd.DataFrame) -> set[str]:
    """Journey ids whose first purchase is at or before the prediction timestamp."""
    if "first_purchase_ts" in prediction.columns:
        purchases = prediction["first_purchase_ts"]
    else:
        raise KeyError("prediction must carry first_purchase_ts; use attach_purchase_times")
    mask = purchases.notna() & (purchases <= prediction["prediction_ts"])
    return set(prediction.loc[mask, "journey_id"])


def attach_purchase_times(prediction: pd.DataFrame, touchpoint: pd.DataFrame) -> pd.DataFrame:
    """Add each journey's first purchase timestamp so eligibility can be tested."""
    purchase_ts = (
        touchpoint.loc[touchpoint["event_type"] == "purchase"]
        .groupby("journey_id")["event_ts_utc"]
        .min()
        .rename("first_purchase_ts")
    )
    return prediction.merge(purchase_ts, on="journey_id", how="left")


def eligibility_summary(flags: pd.DataFrame) -> pd.DataFrame:
    """Rows, positives and conversion rate for the kept and excluded populations."""
    rows = []
    for label, subset in (
        ("eligible", flags[flags["eligible"]]),
        ("excluded (all reasons)", flags[~flags["eligible"]]),
        ("excluded: no product_view", flags[flags["exclusion_reason"].str.startswith("no product_view")]),
        (
            "excluded: purchase at/before point",
            flags[flags["exclusion_reason"].str.startswith("purchase at")],
        ),
    ):
        rows.append(
            {
                "population": label,
                "journeys": len(subset),
                "converted": int(subset["converted_within_7d"].sum()),
                "conversion_rate": float(subset["converted_within_7d"].mean()) if len(subset) else np.nan,
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P6.03 — right-censoring check
# ---------------------------------------------------------------------------
def censoring_table(frame: pd.DataFrame, data_end: str = "2026-06-30") -> pd.DataFrame:
    """Conversion rate by distance from the prediction date to the end of the data.

    If the label were built from a truncated 7-day window, conversion would fall sharply in
    the final week. If it does not, no journeys need excluding for censoring.
    """
    out = frame.copy()
    out["days_to_end"] = (pd.Timestamp(data_end) - pd.to_datetime(out["prediction_date"])).dt.days
    buckets = [-1, 6, 13, 29, 59, 89, 180, 10_000]
    labels = ["0-6", "7-13", "14-29", "30-59", "60-89", "90-180", "180+"]
    out["bucket"] = pd.cut(out["days_to_end"], buckets, labels=labels)

    table = (
        out.groupby("bucket", observed=True)["converted_within_7d"]
        .agg(journeys="size", converted="sum", conversion_rate="mean")
        .reset_index()
    )
    table["bucket"] = table["bucket"].astype(str)
    return table


# ---------------------------------------------------------------------------
# P6.04 — temporal split
# ---------------------------------------------------------------------------
def temporal_split(
    frame: pd.DataFrame,
    splits: Mapping[str, Mapping[str, str]],
    date_column: str = "prediction_date",
) -> pd.DataFrame:
    """Assign each row to train / validation / test and assert the periods do not overlap."""
    out = frame.copy()
    dates = pd.to_datetime(out[date_column])
    out["split"] = pd.NA

    for name, window in splits.items():
        start = pd.Timestamp(window["start"])
        end = pd.Timestamp(window["end"])
        mask = dates.between(start, end)
        out.loc[mask, "split"] = name

    # Validate the window definitions before validating the rows: an overlapping
    # specification is the more fundamental error and must not be masked by a coverage
    # failure on a subset of rows.
    ordered = sorted(splits.items(), key=lambda item: item[1]["start"])
    for (early_name, early), (late_name, late) in zip(ordered, ordered[1:]):
        if pd.Timestamp(early["end"]) >= pd.Timestamp(late["start"]):
            raise AssertionError(f"splits overlap: {early_name} ends on/after {late_name} starts")

    if out["split"].isna().any():
        uncovered = int(out["split"].isna().sum())
        raise AssertionError(f"{uncovered} rows fall outside every declared split window")

    out["split"] = pd.Categorical(out["split"], categories=list(splits), ordered=True)
    return out


def split_summary(frame: pd.DataFrame, label: str = "converted_within_7d") -> pd.DataFrame:
    """Rows, positives and prevalence per split."""
    summary = (
        frame.groupby("split", observed=True)[label]
        .agg(journeys="size", positives="sum", prevalence="mean")
        .reset_index()
    )
    summary["share_pct"] = 100 * summary["journeys"] / summary["journeys"].sum()
    return summary


# ---------------------------------------------------------------------------
# P6.05 / P6.06 — features
# ---------------------------------------------------------------------------
CUSTOMER_STATIC_FEATURES: tuple[str, ...] = (
    "city_tier",
    "region",
    "annual_income_band",
    "preferred_language",
    "preferred_device",
    "acquisition_channel",
    "app_user_flag",
)


def journey_features(
    touchpoint: pd.DataFrame,
    prediction: pd.DataFrame,
    orders: pd.DataFrame,
    customer_dim: pd.DataFrame,
    calendar: pd.DataFrame,
) -> pd.DataFrame:
    """Features built strictly from events at or before the prediction point."""
    prior = touchpoint[
        [
            "journey_id",
            "event_ts_utc",
            "session_id",
            "channel",
            "campaign_id",
            "payment_failure_flag",
        ]
    ].merge(
        prediction[["journey_id", "prediction_ts"]], on="journey_id", how="inner"
    )
    prior = prior.loc[prior["event_ts_utc"] <= prior["prediction_ts"]]

    grouped = prior.groupby("journey_id")
    features = pd.DataFrame(index=grouped.size().index)
    features["n_events_so_far"] = grouped.size()
    features["n_sessions_so_far"] = grouped["session_id"].nunique()
    features["n_channels_so_far"] = grouped["channel"].nunique()
    features["n_campaigns_so_far"] = grouped["campaign_id"].nunique()
    features["payment_failure_before"] = grouped["payment_failure_flag"].max().astype(int)

    first_ts = grouped["event_ts_utc"].min()
    features["time_since_first_event_minutes"] = (
        (prediction.set_index("journey_id")["prediction_ts"] - first_ts).dt.total_seconds() / 60
    )

    # attributes of the earliest touch and of the prediction event itself
    earliest = prior.sort_values(["event_ts_utc", "session_id"], kind="mergesort").groupby(
        "journey_id"
    )["channel"].first()
    features["first_touch_channel"] = earliest

    last_campaign = (
        prior.dropna(subset=["campaign_id"])
        .sort_values("event_ts_utc", kind="mergesort")
        .groupby("journey_id")["campaign_id"]
        .last()
    )
    features["last_campaign_id"] = last_campaign

    features = features.reset_index().merge(
        prediction[
            [
                "journey_id",
                "prediction_ts",
                "prediction_date",
                "product_category",
                "device_type",
                "platform",
                "region_observed",
                "customer_id",
                "hour_ist",
                "dow_ist",
                "is_weekend",
            ]
        ],
        on="journey_id",
        how="left",
    )

    # calendar
    festival = calendar.set_index("date")["festival_period_flag"]
    features["festival_flag"] = pd.to_datetime(features["prediction_date"]).map(festival).fillna(0).astype(int)

    return features


def add_campaign_attributes(features: pd.DataFrame, campaign_day: pd.DataFrame) -> pd.DataFrame:
    """Attach objective / creative / bid strategy of the last campaign touched so far."""
    attributes = campaign_day[
        ["campaign_id", "campaign_objective", "creative_type", "bid_strategy"]
    ].drop_duplicates("campaign_id")
    out = features.merge(
        attributes, left_on="last_campaign_id", right_on="campaign_id", how="left"
    )
    return out.drop(columns=["campaign_id"])


def add_customer_features(
    features: pd.DataFrame, customer_dim: pd.DataFrame, orders: pd.DataFrame
) -> pd.DataFrame:
    """Attach only the customer attributes that are static, plus tenure and prior orders.

    The mid-2026 snapshot fields (``lifetime_*``, ``days_since_last_purchase``,
    ``return_rate_12m``, ``avg_discount_pct``, ``churn_180d_label``) are **not** attached:
    they describe the customer after many of these journeys (DQ-007).
    """
    static = customer_dim[["customer_id", "signup_date", *CUSTOMER_STATIC_FEATURES]].copy()
    out = features.merge(static, on="customer_id", how="left")

    out["is_anonymous"] = out["customer_id"].isna().astype(int)
    signup = pd.to_datetime(out["signup_date"])
    out["tenure_days"] = (pd.to_datetime(out["prediction_date"]) - signup).dt.days

    # prior orders: strictly before the prediction point, from the order table only
    prior_orders = (
        out.loc[out["customer_id"].notna(), ["journey_id", "customer_id", "prediction_ts"]]
        .merge(
            orders[["customer_id", "order_ts_utc"]],
            on="customer_id",
            how="inner",
        )
    )
    prior_orders = prior_orders.loc[prior_orders["order_ts_utc"] < prior_orders["prediction_ts"]]
    counts = prior_orders.groupby("journey_id").size().rename("prior_orders_before_point")
    out = out.merge(counts, on="journey_id", how="left")
    out["prior_orders_before_point"] = out["prior_orders_before_point"].fillna(0).astype(int)
    return out.drop(columns=["signup_date"])


def model_table(
    touchpoint: pd.DataFrame,
    journey: pd.DataFrame,
    orders: pd.DataFrame,
    customer_dim: pd.DataFrame,
    calendar: pd.DataFrame,
    campaign_day: pd.DataFrame,
    splits: Mapping[str, Mapping[str, str]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build the leak-free, one-row-per-eligible-journey table plus its eligibility flags."""
    prediction = attach_purchase_times(prediction_points(touchpoint), touchpoint)
    flags = eligibility_table(prediction, journey)

    eligible_ids = set(flags.loc[flags["eligible"], "journey_id"])
    prediction = prediction.loc[prediction["journey_id"].isin(eligible_ids)]

    features = journey_features(touchpoint, prediction, orders, customer_dim, calendar)
    features = add_campaign_attributes(features, campaign_day)
    features = add_customer_features(features, customer_dim, orders)

    labels = journey[["journey_id", "converted_within_7d"]]
    frame = features.merge(labels, on="journey_id", how="left", validate="one_to_one")
    frame = temporal_split(frame, splits)

    if frame["journey_id"].duplicated().any():
        raise AssertionError("model table is not one row per journey")

    return frame, flags


MODEL_FEATURES: tuple[str, ...] = (
    "first_touch_channel",
    "n_events_so_far",
    "n_sessions_so_far",
    "n_channels_so_far",
    "n_campaigns_so_far",
    "time_since_first_event_minutes",
    "payment_failure_before",
    "product_category",
    "device_type",
    "platform",
    "region_observed",
    "hour_ist",
    "dow_ist",
    "is_weekend",
    "festival_flag",
    "campaign_objective",
    "creative_type",
    "bid_strategy",
    "city_tier",
    "region",
    "annual_income_band",
    "preferred_language",
    "preferred_device",
    "acquisition_channel",
    "app_user_flag",
    "tenure_days",
    "prior_orders_before_point",
    "is_anonymous",
)

CATEGORICAL_FEATURES: frozenset[str] = frozenset(
    {
        "first_touch_channel",
        "product_category",
        "device_type",
        "platform",
        "region_observed",
        "campaign_objective",
        "creative_type",
        "bid_strategy",
        "city_tier",
        "region",
        "annual_income_band",
        "preferred_language",
        "preferred_device",
        "acquisition_channel",
    }
)

#: Snapshot fields that describe the customer **after** many journeys (DQ-007).
LEAKY_SNAPSHOT_FEATURES: tuple[str, ...] = (
    "lifetime_orders",
    "lifetime_gmv_inr",
    "days_since_last_purchase",
    "return_rate_12m",
    "avg_discount_pct",
    "churn_180d_label",
    "loyalty_tier",
    "customer_segment",
)

#: Whole-journey features: they need the journey to have ended, so they are leakage too.
LEAKY_JOURNEY_FEATURES: tuple[str, ...] = (
    "n_events",
    "n_sessions",
    "n_channels",
    "last_event_ts_utc",
    "last_touch_channel",
    "n_orders",
    "n_purchase_rows",
)


def feature_catalogue() -> pd.DataFrame:
    """Every candidate feature with its availability, leakage risk and decision."""
    rows: list[dict[str, Any]] = []

    def add(feature: str, source: str, available: str, risk: str, decision: str, reason: str) -> None:
        rows.append(
            {
                "feature": feature,
                "source_column": source,
                "available_at_prediction_point": available,
                "leakage_risk": risk,
                "decision": decision,
                "reason": reason,
            }
        )

    allowed = [
        ("first_touch_channel", "touchpoint.channel", "earliest event"),
        ("n_events_so_far", "touchpoint.event_type", "events <= point"),
        ("n_sessions_so_far", "touchpoint.session_id", "events <= point"),
        ("n_channels_so_far", "touchpoint.channel", "events <= point"),
        ("n_campaigns_so_far", "touchpoint.campaign_id", "events <= point"),
        ("time_since_first_event_minutes", "touchpoint.event_ts_utc", "events <= point"),
        ("payment_failure_before", "touchpoint.payment_failure_flag", "events < point; usually 0 because failures occur at checkout after the view"),
        ("product_category", "touchpoint.product_category", "prediction event"),
        ("device_type", "touchpoint.device_type", "prediction event"),
        ("platform", "touchpoint.platform", "prediction event"),
        ("region_observed", "touchpoint.region_observed", "prediction event"),
        ("hour_ist", "touchpoint.event_ts_ist", "prediction event"),
        ("dow_ist", "touchpoint.event_ts_ist", "prediction event"),
        ("is_weekend", "touchpoint.event_ts_ist", "prediction event"),
        ("festival_flag", "calendar.festival_period_flag", "prediction date"),
        ("campaign_objective", "campaign_day.campaign_objective", "campaign of a prior touch"),
        ("creative_type", "campaign_day.creative_type", "campaign of a prior touch"),
        ("bid_strategy", "campaign_day.bid_strategy", "campaign of a prior touch"),
        ("city_tier", "customer_dim.city_tier", "static attribute"),
        ("region", "customer_dim.region", "static attribute"),
        ("annual_income_band", "customer_dim.annual_income_band", "static attribute"),
        ("preferred_language", "customer_dim.preferred_language", "static attribute"),
        ("preferred_device", "customer_dim.preferred_device", "static attribute"),
        ("acquisition_channel", "customer_dim.acquisition_channel", "static attribute"),
        ("app_user_flag", "customer_dim.app_user_flag", "static attribute"),
        ("tenure_days", "customer_dim.signup_date", "signup date <= point"),
        ("prior_orders_before_point", "order.order_ts_utc", "orders strictly before point"),
        ("is_anonymous", "touchpoint.customer_id", "known at the point"),
    ]
    for feature, source, availability in allowed:
        add(feature, source, "Y", "none", "include", f"available at the point ({availability})")

    banned = [
        ("converted_within_7d", "touchpoint.converted_within_7d", "is the label"),
        ("order_id", "touchpoint.order_id", "purchase-only, observed after the point"),
        ("order_value_inr", "touchpoint.order_value_inr", "purchase-only outcome"),
        ("discount_value_inr", "touchpoint.discount_value_inr", "purchase-only outcome"),
        ("contribution_margin_inr", "touchpoint.contribution_margin_inr", "purchase-only outcome"),
        ("returned_within_30d", "touchpoint.returned_within_30d", "observed up to 30 days later"),
        ("touch_position", "touchpoint.touch_position", "requires the journey to have ended"),
        ("attribution_credit_linear", "touchpoint.attribution_credit_linear", "requires the full journey"),
        ("attribution_credit_last_touch", "touchpoint.attribution_credit_last_touch", "requires the full journey"),
        ("n_events", "journey.n_events", "total journey length"),
        ("n_sessions", "journey.n_sessions", "total journey length"),
        ("n_channels", "journey.n_channels", "final channel set"),
        ("last_event_ts_utc", "journey.last_event_ts_utc", "future event time"),
        ("last_touch_channel", "journey.last_touch_channel", "future touch"),
        ("n_orders", "journey.n_orders", "outcome"),
        ("n_purchase_rows", "journey.n_purchase_rows", "outcome"),
        ("total_order_value_inr", "journey.total_order_value_inr", "outcome"),
        ("total_discount_value_inr", "journey.total_discount_value_inr", "outcome"),
        ("total_contribution_margin_inr", "journey.total_contribution_margin_inr", "outcome"),
        ("any_return", "journey.any_return", "outcome"),
        ("any_payment_failure", "journey.any_payment_failure", "includes failures after the point"),
        ("fraud_review_flag", "touchpoint.fraud_review_flag", "may be set after the point"),
        ("ingestion_ts_utc", "touchpoint.ingestion_ts_utc", "warehouse artefact, not behaviour"),
        ("event_date_reported", "touchpoint.event_date_reported", "audit field, drifts by a day"),
        ("lifetime_orders", "customer_dim.lifetime_orders", "snapshot refreshed mid-2026"),
        ("lifetime_gmv_inr", "customer_dim.lifetime_gmv_inr", "snapshot refreshed mid-2026"),
        ("days_since_last_purchase", "customer_dim.days_since_last_purchase", "snapshot refreshed mid-2026"),
        ("return_rate_12m", "customer_dim.return_rate_12m", "snapshot refreshed mid-2026"),
        ("avg_discount_pct", "customer_dim.avg_discount_pct", "snapshot refreshed mid-2026"),
        ("churn_180d_label", "customer_dim.churn_180d_label", "future outcome label"),
        ("loyalty_tier", "customer_dim.loyalty_tier", "snapshot state, may post-date the journey"),
        ("customer_segment", "customer_dim.customer_segment", "snapshot state, may post-date the journey"),
    ]
    for feature, source, reason in banned:
        add(feature, source, "N", "high", "exclude", reason)

    add("gender", "customer_dim.gender", "Y", "fairness", "diagnostics_only", "not a model feature (S20)")
    add("age", "customer_dim.age", "Y", "fairness", "diagnostics_only", "not a model feature (S20)")
    add("age_clean", "customer_dim.age_clean", "Y", "fairness", "diagnostics_only", "not a model feature (S20)")
    add("experiment_group", "customer_dim.experiment_group", "Y", "design", "ablation_only", "encodes the assignment mechanism")
    add("personalisation_consent", "customer_dim.personalisation_consent", "Y", "design", "ablation_only", "encodes the selection mechanism")

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P6.06 — the leakage demonstration
# ---------------------------------------------------------------------------
def _quick_pipeline(features: Sequence[str], reference: pd.DataFrame) -> Pipeline:
    """Impute + scale numerics, impute + one-hot categoricals, then logistic regression.

    Categoricals are detected from dtype rather than a fixed list, so the ablation's leaky
    columns (``loyalty_tier``, ``customer_segment``, ``last_touch_channel``) are encoded
    correctly instead of being fed to a median imputer.
    """
    categorical = [f for f in features if not pd.api.types.is_numeric_dtype(reference[f])]
    numeric = [f for f in features if f not in categorical]
    transformers = [
        ("num", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), numeric)
    ]
    if categorical:
        transformers.append(
            (
                "cat",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="constant", fill_value="Missing")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                categorical,
            )
        )
    return Pipeline(
        [
            ("prepare", ColumnTransformer(transformers)),
            ("model", LogisticRegression(max_iter=2000, random_state=SEED)),
        ]
    )


def leakage_ablation(
    frame: pd.DataFrame,
    extra_features: Mapping[str, Sequence[str]],
) -> pd.DataFrame:
    """Validation AUC with and without each extra (leaky) feature set.

    Fitted on train and scored on **validation**. The test period is not touched, because
    the test set is evaluated once in Phase 8 (S8).
    """
    train = frame.loc[frame["split"] == "train"]
    validation = frame.loc[frame["split"] == "validation"]

    rows = []
    base_features = list(MODEL_FEATURES)
    model = _quick_pipeline(base_features, train)
    model.fit(train[base_features], train["converted_within_7d"].astype(int))
    base_auc = roc_auc_score(
        validation["converted_within_7d"].astype(int), model.predict_proba(validation[base_features])[:, 1]
    )
    rows.append({"feature_set": "allowed features only", "features_added": 0, "validation_auc": base_auc})

    for name, extra in extra_features.items():
        features = base_features + list(extra)
        model = _quick_pipeline(features, train)
        model.fit(train[features], train["converted_within_7d"].astype(int))
        auc = roc_auc_score(
            validation["converted_within_7d"].astype(int), model.predict_proba(validation[features])[:, 1]
        )
        rows.append(
            {
                "feature_set": name,
                "features_added": len(extra),
                "validation_auc": auc,
            }
        )

    out = pd.DataFrame(rows)
    out["auc_lift"] = out["validation_auc"] - base_auc
    return out


def attach_leaky_demo_columns(
    frame: pd.DataFrame, journey: pd.DataFrame, customer_dim: pd.DataFrame
) -> pd.DataFrame:
    """Attach the leaky columns **for the ablation only**.

    Nothing here may reach the final model. The function exists so the demonstration in
    P6.06 can measure how much a leak inflates validation AUC, which is the evidence for
    excluding these columns rather than an assertion that they should be excluded.
    """
    leaked = frame.merge(
        journey[["journey_id", "n_events", "n_sessions", "n_channels", "last_event_ts_utc", "last_touch_channel", "n_orders", "n_purchase_rows"]],
        on="journey_id",
        how="left",
    )
    leaked = leaked.merge(
        customer_dim[["customer_id", *LEAKY_SNAPSHOT_FEATURES]],
        on="customer_id",
        how="left",
    )
    return leaked


def auc_by_feature_set(
    frame: pd.DataFrame, feature_sets: Mapping[str, Sequence[str]]
) -> pd.DataFrame:
    """Validation AUC for explicit feature sets (train-fit, validation-scored).

    Used to decompose the model's apparent power: how much comes from legitimate
    behavioural signal and how much from the synthetic generator's event template.
    The test period is never touched (S8).
    """
    train = frame.loc[frame["split"] == "train"]
    validation = frame.loc[frame["split"] == "validation"]
    y_train = train["converted_within_7d"].astype(int)
    y_validation = validation["converted_within_7d"].astype(int)

    rows = []
    for name, features in feature_sets.items():
        features = list(features)
        model = _quick_pipeline(features, train)
        model.fit(train[features], y_train)
        auc = roc_auc_score(y_validation, model.predict_proba(validation[features])[:, 1])
        rows.append({"feature_set": name, "n_features": len(features), "validation_auc": auc})
    return pd.DataFrame(rows)


def event_position_by_label(frame: pd.DataFrame) -> pd.DataFrame:
    """Distribution of ``n_events_so_far`` by outcome.

    A deterministic relationship here means the feature encodes the label by construction
    rather than describing behaviour.
    """
    table = pd.crosstab(frame["n_events_so_far"], frame["converted_within_7d"], normalize="columns")
    table.columns = [f"label_{int(c)}" for c in table.columns]
    table = table.reset_index()
    return table


# ---------------------------------------------------------------------------
# P6.10 — the formal preprocessing pipeline
# ---------------------------------------------------------------------------
def build_preprocessor(
    features: Sequence[str] = MODEL_FEATURES, *, min_frequency: int = 50
) -> ColumnTransformer:
    """Imputation, rare-category grouping, one-hot encoding and scaling.

    Deliberately a plain ``ColumnTransformer`` with no fitted state of its own: it is always
    fitted inside a :class:`sklearn.pipeline.Pipeline`, so it can only ever see the rows it
    is fitted on. :func:`fit_on_train` is the only supported entry point.

    Rare categories are grouped (``min_frequency``) rather than dropped, so an unseen level
    at scoring time maps to the infrequent bucket instead of producing an all-zero row.
    """
    categorical = [f for f in features if f in CATEGORICAL_FEATURES]
    numeric = [f for f in features if f not in CATEGORICAL_FEATURES]

    numeric_pipeline = Pipeline(
        [("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]
    )
    categorical_pipeline = Pipeline(
        [
            ("impute", SimpleImputer(strategy="constant", fill_value="Missing")),
            (
                "onehot",
                OneHotEncoder(
                    handle_unknown="infrequent_if_exist",
                    min_frequency=min_frequency,
                    sparse_output=False,
                ),
            ),
        ]
    )

    return ColumnTransformer(
        [("num", numeric_pipeline, numeric), ("cat", categorical_pipeline, categorical)]
    )


def build_model_pipeline(
    classifier: Any | None = None,
    *,
    features: Sequence[str] = MODEL_FEATURES,
    min_frequency: int = 50,
) -> Pipeline:
    """Preprocessing plus a classifier as one estimator."""
    if classifier is None:
        classifier = LogisticRegression(max_iter=2000, random_state=SEED)
    return Pipeline(
        [
            ("preprocess", build_preprocessor(features, min_frequency=min_frequency)),
            ("model", classifier),
        ]
    )


def fit_on_train(
    frame: pd.DataFrame,
    *,
    features: Sequence[str] = MODEL_FEATURES,
    label: str = "converted_within_7d",
    classifier: Any | None = None,
    min_frequency: int = 50,
) -> Pipeline:
    """Fit the pipeline on the train split **and nothing else**.

    The function takes the whole frame so the caller does not have to remember to filter,
    but it slices to ``split == "train"`` internally. That makes "fit on train only" a
    property of the code path rather than a convention.
    """
    train = frame.loc[frame["split"] == "train"]
    if len(train) == 0:
        raise ValueError("no train rows found; check the split column")

    pipeline = build_model_pipeline(classifier, features=features, min_frequency=min_frequency)
    pipeline.fit(train[list(features)], train[label].astype(int))
    return pipeline


# ---------------------------------------------------------------------------
# P6.09 — repeat-customer dependence
# ---------------------------------------------------------------------------
def repeat_customer_overlap(frame: pd.DataFrame) -> pd.DataFrame:
    """How much of each split's customer base has already been seen in an earlier split.

    Uses identifiers only — no labels — so it is safe to compute before Phase 8.
    """
    customers = frame[["journey_id", "customer_id", "split"]].dropna(subset=["customer_id"])

    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for split in ("train", "validation", "test"):
        subset = customers.loc[customers["split"] == split]
        present = set(subset["customer_id"])
        previously = present & seen
        rows.append(
            {
                "split": split,
                "identified_journeys": len(subset),
                "unique_customers": len(present),
                "customers_seen_in_earlier_splits": len(previously),
                "pct_customers_seen_earlier": (
                    100 * len(previously) / len(present) if present else np.nan
                ),
                "journeys_from_earlier_customers": int(subset["customer_id"].isin(previously).sum()),
            }
        )
        seen |= present

    return pd.DataFrame(rows)


def grouped_bootstrap_auc(
    y_true: np.ndarray,
    scores: np.ndarray,
    groups: np.ndarray,
    *,
    n_boot: int = 1000,
    seed: int = SEED,
) -> dict[str, float]:
    """AUC with a **customer-clustered** bootstrap confidence interval.

    Journeys from the same customer are not independent, and 55% of test customers also
    appear in train. Resampling journeys would understate the interval; resampling customers
    keeps the dependence intact.

    Row positions are indexed by customer once, then each draw gathers them directly. The
    earlier version rebuilt a boolean mask per sampled customer per draw, which cost about
    2.6 minutes for 300 draws on validation. The draw *sequence* is unchanged, so the
    interval is bit-identical to the one recorded in Phase 6.
    """
    y_true = np.asarray(y_true).astype(int)
    scores = np.asarray(scores, dtype=float)
    groups = np.asarray(groups)

    point = float(roc_auc_score(y_true, scores))

    # one positional index per customer, built in order of first appearance so the sampled
    # sequence matches ``DataFrame["group"].dropna().unique()``
    group_column = pd.Series(groups)
    labels, uniques = pd.factorize(group_column)
    positions = {group: np.flatnonzero(labels == code) for code, group in enumerate(uniques)}

    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(n_boot):
        sample = rng.choice(uniques, size=len(uniques), replace=True)
        picked = np.concatenate([positions[group] for group in sample])
        y_draw = y_true[picked]
        if y_draw.min() == y_draw.max():
            continue
        draws.append(roc_auc_score(y_draw, scores[picked]))

    draws = np.asarray(draws)
    return {
        "auc": point,
        "ci_low": float(np.percentile(draws, 2.5)) if len(draws) else np.nan,
        "ci_high": float(np.percentile(draws, 97.5)) if len(draws) else np.nan,
        "bootstrap_draws": int(len(draws)),
    }


def sensitive_feature_ablation(
    frame: pd.DataFrame, customer_dim: pd.DataFrame
) -> pd.DataFrame:
    """Validation AUC when each excluded sensitive/design field is added back.

    None of these may enter the model: ``gender`` and ``age`` are excluded on fairness
    grounds (S20), and ``experiment_group`` / ``personalisation_consent`` encode the
    assignment mechanism. The ablation shows what excluding them costs.
    """
    lookup = customer_dim.set_index("customer_id")
    augmented = frame.copy()
    for column in ("gender", "age", "experiment_group", "personalisation_consent"):
        augmented[column] = augmented["customer_id"].map(lookup[column])

    base = list(MODEL_FEATURES)
    sets: dict[str, Sequence[str]] = {"allowed only": base}
    for column in ("gender", "age", "experiment_group", "personalisation_consent"):
        sets[f"+ {column}"] = [*base, column]

    out = auc_by_feature_set(augmented, sets)
    out["auc_lift"] = out["validation_auc"] - out.loc[out["feature_set"] == "allowed only", "validation_auc"].iloc[0]
    return out


# ---------------------------------------------------------------------------
# P7.01–P7.03 — development metrics, baselines, non-linear models, imbalance
# ---------------------------------------------------------------------------
#: Phase 7 development may only read these two periods. The test labels are sealed until P8.
DEV_SPLITS: tuple[str, str] = ("train", "validation")

#: The two features that encode the synthetic generator's event template rather than behaviour
#: (DQ-029). Kept as an explicit constant so the honest benchmark cannot drift from the
#: feature list by accident.
STRUCTURAL_FEATURES: tuple[str, str] = ("n_events_so_far", "time_since_first_event_minutes")

#: Non-linear model keys named in PLAN.md P7.02.
NONLINEAR_MODELS: tuple[str, ...] = (
    "lightgbm",
    "xgboost",
    "hist_gradient_boosting",
    "random_forest",
)


def development_rows(frame: pd.DataFrame, split: str) -> pd.DataFrame:
    """Rows for one development period, refusing anything but train/validation.

    This is the executable form of S8: a Phase 7 step that accidentally asks for the test
    period fails loudly instead of leaking the future into model selection.
    """
    if split not in DEV_SPLITS:
        raise ValueError(
            f"Phase 7 development uses {DEV_SPLITS} only; got {split!r}. "
            "The test period is sealed until Phase 8 (S8)."
        )
    return frame.loc[frame["split"] == split]


def _fit_pipeline(
    train: pd.DataFrame,
    classifier: Any,
    *,
    features: Sequence[str] = MODEL_FEATURES,
    min_frequency: int = 50,
) -> Pipeline:
    """Fit preprocessing + classifier on train rows only, with an executable guard."""
    if train.empty:
        raise ValueError("no train rows to fit")
    if not set(train["split"].unique()) <= {"train"}:
        raise AssertionError("development pipeline may only be fit on split == 'train' (S8)")

    pipeline = build_model_pipeline(classifier, features=features, min_frequency=min_frequency)
    pipeline.fit(train[list(features)], train["converted_within_7d"].astype(int))
    return pipeline


def _score(pipeline: Pipeline, rows: pd.DataFrame, *, features: Sequence[str] = MODEL_FEATURES) -> np.ndarray:
    return np.asarray(pipeline.predict_proba(rows[list(features)])[:, 1], dtype=float)


def reference_baselines(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """P7.01 — prevalence baseline and logistic-regression baseline, validation only.

    The prevalence baseline predicts the train conversion rate for every journey. The
    logistic model uses the Phase 6 pipeline (median impute + scale, one-hot with rare
    categories grouped), so preprocessing is fitted on train and applied to validation.
    """
    train = development_rows(frame, "train")
    validation = development_rows(frame, "validation")
    y_validation = validation["converted_within_7d"].astype(int)

    train_prevalence = float(train["converted_within_7d"].mean())
    prevalence_scores = np.full(len(validation), train_prevalence, dtype=float)

    logistic = LogisticRegression(max_iter=2000, random_state=SEED)
    logistic_pipeline = _fit_pipeline(train, logistic)
    logistic_scores = _score(logistic_pipeline, validation)

    rows = [
        {
            "model": "prevalence baseline",
            "split": "validation",
            **classification_metrics(y_validation, prevalence_scores),
        },
        {
            "model": "logistic regression",
            "split": "validation",
            **classification_metrics(y_validation, logistic_scores),
        },
    ]
    table = pd.DataFrame(rows)
    table["train_prevalence"] = train_prevalence
    curves = {
        "prevalence baseline": prevalence_scores,
        "logistic regression": logistic_scores,
    }
    return table, curves


def structural_benchmark(
    frame: pd.DataFrame, *, n_boot: int = 300, seed: int = SEED
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """P7.01's honest companion: the same logistic model without the generator artefact.

    ``DQ-029`` established that every non-converting journey reaches its first ``product_view``
    on exactly the 3rd event, while converters reach it on the 1st, 2nd or 3rd. Two event
    position features therefore encode the label by construction, and they lift validation AUC
    from 0.7589 to 0.9241 without any behavioural content.

    Reporting only the inflated number would misrepresent the model, so Phase 7 reports both,
    with a customer-clustered interval on the headline (55% of validation customers also appear
    in train — `DQ-031`).
    """
    train = development_rows(frame, "train")
    validation = development_rows(frame, "validation")
    y_validation = validation["converted_within_7d"].astype(int)

    reduced = [feature for feature in MODEL_FEATURES if feature not in STRUCTURAL_FEATURES]
    feature_sets = {
        "all allowed features": list(MODEL_FEATURES),
        "without the 2 structural features": reduced,
    }

    rows = []
    scores: dict[str, np.ndarray] = {}
    for name, features in feature_sets.items():
        pipeline = _fit_pipeline(
            train, LogisticRegression(max_iter=2000, random_state=seed), features=features
        )
        predicted = _score(pipeline, validation, features=features)
        rows.append(
            {
                "feature_set": name,
                "n_features": len(features),
                **classification_metrics(y_validation, predicted),
                "ece": expected_calibration_error(y_validation, predicted),
            }
        )
        scores[name] = predicted

    table = pd.DataFrame(rows)
    clustered = grouped_bootstrap_auc(
        y_validation.to_numpy(),
        scores["all allowed features"],
        validation["customer_id"].fillna("anonymous").to_numpy(),
        n_boot=n_boot,
        seed=seed,
    )

    full = float(table.loc[table["feature_set"] == "all allowed features", "roc_auc"].iloc[0])
    honest = float(table.loc[table["feature_set"] == "without the 2 structural features", "roc_auc"].iloc[0])
    summary: dict[str, Any] = {
        "auc_full": full,
        "auc_without_structural": honest,
        "auc_drop": full - honest,
        "structural_features": list(STRUCTURAL_FEATURES),
        "clustered_ci": clustered,
    }
    return table, summary


def make_classifier(
    name: str,
    *,
    scale_pos_weight: float | None = None,
    seed: int = SEED,
    params: Mapping[str, Any] | None = None,
) -> Any:
    """Construct one non-linear classifier, optionally overriding defaults.

    Defaults are the fixed P7.02 configurations; ``params`` lets P7.04's random search vary
    them. ``random_state`` is always forced to ``seed`` so every trial is reproducible.
    """
    key = name.lower()
    weighted = scale_pos_weight is not None
    overrides = dict(params or {})

    if key == "lightgbm":
        from lightgbm import LGBMClassifier

        base: dict[str, Any] = dict(
            n_estimators=400,
            learning_rate=0.05,
            num_leaves=31,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=50,
            reg_lambda=1.0,
            n_jobs=-1,
            verbosity=-1,
        )
        base.update(overrides)
        base["random_state"] = seed
        if weighted:
            base["scale_pos_weight"] = float(scale_pos_weight)
        return LGBMClassifier(**base)

    if key == "xgboost":
        from xgboost import XGBClassifier

        base = dict(
            n_estimators=400,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            tree_method="hist",
            eval_metric="logloss",
            n_jobs=-1,
        )
        base.update(overrides)
        base["random_state"] = seed
        if weighted:
            base["scale_pos_weight"] = float(scale_pos_weight)
        return XGBClassifier(**base)

    if key in {"hist_gradient_boosting", "histgb"}:
        from sklearn.ensemble import HistGradientBoostingClassifier

        base = dict(
            max_iter=400,
            learning_rate=0.05,
            max_leaf_nodes=31,
            min_samples_leaf=50,
            l2_regularization=1.0,
        )
        base.update(overrides)
        base["random_state"] = seed
        if weighted:
            base["class_weight"] = "balanced"
        return HistGradientBoostingClassifier(**base)

    if key in {"random_forest", "randomforest"}:
        from sklearn.ensemble import RandomForestClassifier

        base = dict(
            n_estimators=400,
            min_samples_leaf=20,
            max_features="sqrt",
            # Single-threaded on purpose (S9). With ``n_jobs=-1`` the trees are summed in a
            # thread-dependent order and predictions move by ~3e-16 between runs, which breaks
            # bit-for-bit reproduction for no measurable speed benefit at this size (8.8s vs
            # 1.8s). Reproducibility wins.
            n_jobs=1,
        )
        base.update(overrides)
        base["random_state"] = seed
        if weighted:
            base["class_weight"] = "balanced"
        return RandomForestClassifier(**base)

    raise ValueError(f"Unknown non-linear model {name!r}; expected one of {NONLINEAR_MODELS}")


def nonlinear_comparison(
    frame: pd.DataFrame,
    *,
    models: Sequence[str] = NONLINEAR_MODELS,
) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """P7.02 — validation metrics for each non-linear model, trained on train only."""
    train = development_rows(frame, "train")
    validation = development_rows(frame, "validation")
    y_validation = validation["converted_within_7d"].astype(int)

    rows = []
    curves: dict[str, np.ndarray] = {}
    for name in models:
        pipeline = _fit_pipeline(train, make_classifier(name))
        scores = _score(pipeline, validation)
        rows.append(
            {
                "model": name,
                "split": "validation",
                **classification_metrics(y_validation, scores),
                "ece": expected_calibration_error(y_validation, scores),
            }
        )
        curves[name] = scores

    return pd.DataFrame(rows), curves


def undersample_training(train: pd.DataFrame, *, seed: int = SEED) -> pd.DataFrame:
    """Randomly undersample the majority class **inside the train period only**.

    Returns a new frame with every train positive and an equal-sized random sample of train
    negatives. The caller's frame is not mutated, and the function refuses any row that is
    not in the train split.
    """
    if train.empty:
        raise ValueError("no train rows to resample")
    if not set(train["split"].unique()) <= {"train"}:
        raise AssertionError("resampling may only touch split == 'train' (S8)")

    labels = train["converted_within_7d"].astype(int)
    positives = train.loc[labels == 1]
    negatives = train.loc[labels == 0]
    if positives.empty or negatives.empty:
        raise ValueError("cannot resample a split with only one class")

    n_keep = min(len(positives), len(negatives))
    sampled_negatives = negatives.sample(n=n_keep, random_state=seed)
    resampled = pd.concat([positives, sampled_negatives]).sample(frac=1.0, random_state=seed)
    return resampled.reset_index(drop=True)


def choose_imbalance_strategy(table: pd.DataFrame, *, pr_auc_tolerance: float = 0.002) -> str:
    """Pick by PR-AUC **and** calibration without chasing noise.

    Variants within ``pr_auc_tolerance`` (0.2 PR-AUC points) of the best ranking model are
    treated as statistically indistinguishable; among those, the best-calibrated variant
    (lowest ECE, then Brier) wins. This stops a 0.0001 PR-AUC edge from buying a large
    probability distortion.
    """
    best_pr_auc = float(table["pr_auc"].max())
    contenders = table.loc[table["pr_auc"] >= best_pr_auc - pr_auc_tolerance]
    ranked = contenders.sort_values(["ece", "brier", "pr_auc"], ascending=[True, True, False])
    return str(ranked.iloc[0]["strategy"])


def imbalance_comparison(
    frame: pd.DataFrame,
    *,
    model_name: str = "lightgbm",
) -> tuple[pd.DataFrame, dict[str, np.ndarray], str]:
    """P7.03 — compare no weighting, class weights and train-only undersampling.

    All three variants are trained on the train period and scored on validation. The
    chosen variant is selected by PR-AUC and calibration; formal calibration is P7.05, so
    the ECE reported here is the evidence that weighting/resampling distorts probabilities.
    """
    train = development_rows(frame, "train")
    validation = development_rows(frame, "validation")
    y_train = train["converted_within_7d"].astype(int)
    y_validation = validation["converted_within_7d"].astype(int)
    positives = int(y_train.sum())
    negatives = int(len(y_train) - positives)
    scale_pos_weight = negatives / positives

    variants: list[tuple[str, float | None, pd.DataFrame, str]] = [
        ("none", None, train, "default probabilities"),
        ("class_weight", scale_pos_weight, train, "scale_pos_weight = neg/pos"),
        ("undersample", None, undersample_training(train), "1:1 train-only undersampling"),
    ]

    rows = []
    curves: dict[str, np.ndarray] = {}
    for strategy, weight, fit_rows, description in variants:
        pipeline = _fit_pipeline(fit_rows, make_classifier(model_name, scale_pos_weight=weight))
        scores = _score(pipeline, validation)
        rows.append(
            {
                "model": model_name,
                "strategy": strategy,
                "description": description,
                "train_rows": int(len(fit_rows)),
                "train_positives": int(fit_rows["converted_within_7d"].sum()),
                "train_negatives": int(len(fit_rows) - fit_rows["converted_within_7d"].sum()),
                **classification_metrics(y_validation, scores),
                "ece": expected_calibration_error(y_validation, scores),
                "mean_predicted": float(scores.mean()),
            }
        )
        curves[strategy] = scores

    table = pd.DataFrame(rows)
    chosen = choose_imbalance_strategy(table)
    return table, curves, chosen


# ---------------------------------------------------------------------------
# P7.04 — time-ordered validation split and seeded random search
# ---------------------------------------------------------------------------
TUNING_MODELS: tuple[str, ...] = ("hist_gradient_boosting", "lightgbm", "xgboost")


def time_ordered_validation_split(
    validation: pd.DataFrame, *, fraction: float = 0.5
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split validation into an earlier tuning half and a later holdout half.

    The split is chronological (``prediction_ts``, tie-broken by ``journey_id``) so the
    holdout is genuinely later validation. Both halves must contain both classes.
    """
    if not 0.0 < fraction < 1.0:
        raise ValueError("fraction must be strictly between 0 and 1")
    if validation.empty:
        raise ValueError("no validation rows to split")
    if not set(validation["split"].unique()) <= {"validation"}:
        raise AssertionError("time-ordered split expects validation rows only")

    ordered = validation.sort_values(
        ["prediction_ts", "journey_id"], kind="mergesort"
    ).reset_index(drop=True)
    cut = int(len(ordered) * fraction)
    early = ordered.iloc[:cut].copy()
    late = ordered.iloc[cut:].copy()

    if early.empty or late.empty:
        raise ValueError("split produced an empty half")
    if early["converted_within_7d"].nunique() < 2 or late["converted_within_7d"].nunique() < 2:
        raise ValueError("each half must contain both classes")
    if set(early["journey_id"]).intersection(late["journey_id"]):
        raise AssertionError("split halves overlap by journey_id")
    if len(early) + len(late) != len(validation):
        raise AssertionError("split does not cover every validation row")
    if early["prediction_ts"].max() > late["prediction_ts"].min():
        raise AssertionError("split is not time-ordered")

    return early.reset_index(drop=True), late.reset_index(drop=True)


def sample_hyperparameters(model_name: str, rng: np.random.Generator) -> dict[str, Any]:
    """Draw one point from a deliberately small random-search space."""
    key = model_name.lower()
    if key == "lightgbm":
        return {
            "n_estimators": int(rng.choice([200, 300, 400, 500])),
            "learning_rate": float(rng.choice([0.02, 0.03, 0.05, 0.08])),
            "num_leaves": int(rng.choice([15, 31, 63])),
            "min_child_samples": int(rng.choice([20, 50, 100])),
            "subsample": float(rng.choice([0.7, 0.8, 0.9])),
            "colsample_bytree": float(rng.choice([0.6, 0.8, 1.0])),
            "reg_lambda": float(rng.choice([0.0, 1.0, 5.0])),
        }
    if key == "xgboost":
        return {
            "n_estimators": int(rng.choice([200, 300, 400, 500])),
            "learning_rate": float(rng.choice([0.02, 0.03, 0.05, 0.08])),
            "max_depth": int(rng.choice([3, 4, 6, 8])),
            "min_child_weight": int(rng.choice([1, 5, 10])),
            "subsample": float(rng.choice([0.7, 0.8, 0.9])),
            "colsample_bytree": float(rng.choice([0.6, 0.8, 1.0])),
            "reg_lambda": float(rng.choice([0.0, 1.0, 5.0])),
        }
    if key in {"hist_gradient_boosting", "histgb"}:
        return {
            "max_iter": int(rng.choice([200, 300, 400, 500])),
            "learning_rate": float(rng.choice([0.02, 0.03, 0.05, 0.08])),
            "max_leaf_nodes": int(rng.choice([15, 31, 63])),
            "min_samples_leaf": int(rng.choice([20, 50, 100])),
            "l2_regularization": float(rng.choice([0.0, 1.0, 5.0])),
        }
    raise ValueError(f"Cannot sample hyper-parameters for {model_name!r}")


def tune_on_validation(
    frame: pd.DataFrame,
    *,
    models: Sequence[str] = TUNING_MODELS,
    n_trials: int = 10,
    seed: int = SEED,
    val_fraction: float = 0.5,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """P7.04 — seeded random search on the earlier validation half only.

    Every trial is fitted on train and scored on ``val_tune``. The later validation half is
    recorded in the best-config payload but is **never** used by the search. Logistic
    regression is included as an untuned benchmark so a tuned model that fails to beat it is
    visible in the log.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    train = development_rows(frame, "train")
    validation = development_rows(frame, "validation")
    val_tune, val_holdout = time_ordered_validation_split(validation, fraction=val_fraction)
    y_tune = val_tune["converted_within_7d"].astype(int)
    rng = np.random.default_rng(seed)

    rows: list[dict[str, Any]] = []

    started = time.perf_counter()
    logistic_pipeline = _fit_pipeline(train, LogisticRegression(max_iter=2000, random_state=seed))
    logistic_scores = _score(logistic_pipeline, val_tune)
    rows.append(
        {
            "trial": 0,
            "model": "logistic_benchmark",
            "params": json.dumps({}, sort_keys=True),
            "is_benchmark": True,
            **classification_metrics(y_tune, logistic_scores),
            "ece": expected_calibration_error(y_tune, logistic_scores),
            "fit_seconds": round(time.perf_counter() - started, 3),
        }
    )

    trial = 0
    for model_name in models:
        for _ in range(n_trials):
            trial += 1
            params = sample_hyperparameters(model_name, rng)
            started = time.perf_counter()
            pipeline = _fit_pipeline(
                train, make_classifier(model_name, seed=seed, params=params)
            )
            scores = _score(pipeline, val_tune)
            rows.append(
                {
                    "trial": trial,
                    "model": model_name,
                    "params": json.dumps(params, sort_keys=True),
                    "is_benchmark": False,
                    **classification_metrics(y_tune, scores),
                    "ece": expected_calibration_error(y_tune, scores),
                    "fit_seconds": round(time.perf_counter() - started, 3),
                }
            )

    log = pd.DataFrame(rows)
    ranked = log.sort_values(["pr_auc", "brier", "log_loss"], ascending=[False, True, True])
    winner = ranked.iloc[0]
    best = {
        "model": str(winner["model"]),
        "params": json.loads(winner["params"]),
        "selection_metric": "val_tune PR-AUC (tie-break: Brier, log-loss)",
        "val_tune": {
            "n": int(winner["n"]),
            "positives": int(winner["positives"]),
            "prevalence": float(winner["prevalence"]),
            "pr_auc": float(winner["pr_auc"]),
            "roc_auc": float(winner["roc_auc"]),
            "brier": float(winner["brier"]),
            "log_loss": float(winner["log_loss"]),
            "ece": float(winner["ece"]),
        },
        "val_tune_window": [
            val_tune["prediction_ts"].min().isoformat(),
            val_tune["prediction_ts"].max().isoformat(),
        ],
        "val_holdout_window": [
            val_holdout["prediction_ts"].min().isoformat(),
            val_holdout["prediction_ts"].max().isoformat(),
        ],
        "val_tune_rows": int(len(val_tune)),
        "val_holdout_rows": int(len(val_holdout)),
        "seed": seed,
        "models_tuned": list(models),
        "n_trials_per_model": n_trials,
    }
    return log, best


def build_selected_classifier(config: Mapping[str, Any], *, seed: int = SEED) -> Any:
    """Instantiate the classifier chosen by :func:`tune_on_validation`."""
    model = str(config["model"])
    if model in {"logistic", "logistic_benchmark", "logistic regression"}:
        return LogisticRegression(max_iter=2000, random_state=seed)
    return make_classifier(model, seed=seed, params=config.get("params") or {})


def fit_selected(
    frame: pd.DataFrame, config: Mapping[str, Any], *, seed: int = SEED
) -> Pipeline:
    """Fit the selected configuration on train only."""
    train = development_rows(frame, "train")
    return _fit_pipeline(train, build_selected_classifier(config, seed=seed))


# ---------------------------------------------------------------------------
# P7.05 — calibration on the tuning half, evaluation on the later half
# ---------------------------------------------------------------------------
CALIBRATION_METHODS: tuple[str, str] = ("isotonic", "sigmoid")


def fit_calibrator(
    pipeline: Pipeline,
    calibration_rows: pd.DataFrame,
    *,
    method: str,
    features: Sequence[str] = MODEL_FEATURES,
) -> CalibratedClassifierCV:
    """Fit isotonic or Platt scaling on already-fitted model predictions."""
    if method not in CALIBRATION_METHODS:
        raise ValueError(f"Unknown calibration method {method!r}; expected {CALIBRATION_METHODS}")
    calibrator = CalibratedClassifierCV(FrozenEstimator(pipeline), method=method, cv=None)
    calibrator.fit(
        calibration_rows[list(features)],
        calibration_rows["converted_within_7d"].astype(int),
    )
    return calibrator


def calibration_comparison(
    pipeline: Pipeline,
    val_fit: pd.DataFrame,
    val_eval: pd.DataFrame,
    *,
    methods: Sequence[str] = CALIBRATION_METHODS,
    features: Sequence[str] = MODEL_FEATURES,
) -> tuple[pd.DataFrame, dict[str, np.ndarray], str, np.ndarray]:
    """P7.05 — fit calibrators on ``val_fit``, evaluate before/after on ``val_eval``.

    Returns the comparison table, calibrated probabilities by method, the chosen method and
    the raw holdout probabilities. Selection is by holdout Brier, then ECE.
    """
    for label, rows in (("val_fit", val_fit), ("val_eval", val_eval)):
        if rows.empty:
            raise ValueError(f"{label} is empty")
        if not set(rows["split"].unique()) <= {"validation"}:
            raise AssertionError(f"{label} must contain validation rows only")

    y_eval = val_eval["converted_within_7d"].astype(int)
    raw_eval = _score(pipeline, val_eval, features=features)
    before = classification_metrics(y_eval, raw_eval)

    rows = []
    curves: dict[str, np.ndarray] = {}
    for method in methods:
        calibrator = fit_calibrator(pipeline, val_fit, method=method, features=features)
        calibrated = np.asarray(
            calibrator.predict_proba(val_eval[list(features)])[:, 1], dtype=float
        )
        after = classification_metrics(y_eval, calibrated)
        rows.append(
            {
                "method": method,
                "n": int(len(y_eval)),
                "positives": int(y_eval.sum()),
                "prevalence": float(y_eval.mean()),
                "brier_before": float(before["brier"]),
                "brier_after": float(after["brier"]),
                "log_loss_before": float(before["log_loss"]),
                "log_loss_after": float(after["log_loss"]),
                "ece_before": expected_calibration_error(y_eval, raw_eval),
                "ece_after": expected_calibration_error(y_eval, calibrated),
                "mean_predicted_before": float(raw_eval.mean()),
                "mean_predicted_after": float(calibrated.mean()),
                "observed_rate": float(y_eval.mean()),
            }
        )
        curves[method] = calibrated

    table = pd.DataFrame(rows)
    chosen = str(
        table.sort_values(["brier_after", "ece_after"], ascending=[True, True]).iloc[0]["method"]
    )
    return table, curves, chosen, raw_eval


# ---------------------------------------------------------------------------
# P7.06 — business-cost threshold on calibrated validation probabilities
# ---------------------------------------------------------------------------
def cost_curve(
    y_true: Any,
    probabilities: Any,
    *,
    cost_action_inr: float,
    incremental_margin_inr: float,
    n_thresholds: int = 201,
) -> tuple[pd.DataFrame, dict[str, float | int]]:
    """Expected INR cost of a targeting rule over probability thresholds.

    Cost is measured against "no intervention":
    ``cost = cost_action * intervened + incremental_margin * missed_positives``.
    The incremental margin is what a would-be-buyer contributes **because of** the
    intervention. Costs are in INR; lower is better.

    **Break-even.** Intervening on a journey with conversion probability ``p`` buys
    ``p * incremental_margin`` of expected margin for a certain ``cost_action_inr``, so the
    rule intervenes only when ``p > cost_action_inr / incremental_margin_inr``. When that
    ratio exceeds 1 no journey clears the bar and the optimum is "intervene on nobody", so
    the threshold is reported clipped to 1 — a probability above 1 is not a threshold.
    """
    y = np.asarray(y_true).astype(int)
    p = np.asarray(probabilities, dtype=float)
    if y.shape != p.shape:
        raise ValueError(f"shape mismatch: y {y.shape} vs probabilities {p.shape}")
    if len(y) == 0:
        raise ValueError("no rows to evaluate")
    if cost_action_inr < 0:
        raise ValueError("cost_action_inr must be non-negative")
    if incremental_margin_inr <= 0:
        raise ValueError("incremental_margin_inr must be positive")

    positives = int(y.sum())
    negatives = int(len(y) - positives)
    cost_none = incremental_margin_inr * positives
    cost_all = cost_action_inr * len(y)

    # Break-even implied by the cost function above: intervene iff p * margin > action.
    break_even_ratio = cost_action_inr / incremental_margin_inr
    theoretical = float(min(break_even_ratio, 1.0))

    grid = np.unique(
        np.concatenate(([0.0, 1.0, theoretical], np.linspace(0.0, 1.0, n_thresholds)))
    )
    rows = []
    for threshold in grid:
        intervened = p >= threshold
        tp = int(np.sum(intervened & (y == 1)))
        fp = int(np.sum(intervened & (y == 0)))
        fn = positives - tp
        tn = negatives - fp
        cost = cost_action_inr * (tp + fp) + incremental_margin_inr * fn
        rows.append(
            {
                "threshold": float(threshold),
                "intervened": int(tp + fp),
                "true_positives": tp,
                "false_positives": fp,
                "false_negatives": fn,
                "true_negatives": tn,
                "intervene_rate": float((tp + fp) / len(y)),
                "precision": float(tp / (tp + fp)) if (tp + fp) else 0.0,
                "recall": float(tp / positives) if positives else 0.0,
                "cost_inr": float(cost),
                "savings_vs_none_inr": float(cost_none - cost),
                "savings_vs_all_inr": float(cost_all - cost),
            }
        )

    table = pd.DataFrame(rows)
    min_cost = float(table["cost_inr"].min())
    contenders = table.loc[np.isclose(table["cost_inr"], min_cost, atol=1e-9)]
    best = contenders.iloc[int((contenders["threshold"] - theoretical).abs().argmin())]
    summary: dict[str, float | int] = {
        "n": int(len(y)),
        "positives": positives,
        "prevalence": float(y.mean()),
        "cost_action_inr": float(cost_action_inr),
        "incremental_margin_inr": float(incremental_margin_inr),
        "break_even_ratio": float(break_even_ratio),
        "theoretical_threshold": float(theoretical),
        "threshold": float(best["threshold"]),
        "intervened": int(best["intervened"]),
        "intervene_rate": float(best["intervene_rate"]),
        "precision": float(best["precision"]),
        "recall": float(best["recall"]),
        "cost_at_threshold_inr": float(best["cost_inr"]),
        "cost_none_inr": float(cost_none),
        "cost_all_inr": float(cost_all),
        "savings_vs_none_inr": float(cost_none - best["cost_inr"]),
        "savings_vs_all_inr": float(cost_all - best["cost_inr"]),
    }
    return table, summary


def threshold_sensitivity(
    y_true: Any,
    probabilities: Any,
    *,
    avg_margin_inr: float,
    taus: Sequence[float] = (0.025, 0.05, 0.10),
    cost_actions_inr: Sequence[float] = (25.0, 50.0, 100.0, 250.0, 1000.0),
    base_tau: float = 0.05,
    base_cost_action_inr: float = 50.0,
) -> pd.DataFrame:
    """Sensitivity of the chosen threshold to the incremental effect and action cost."""
    if avg_margin_inr <= 0:
        raise ValueError("avg_margin_inr must be positive")
    rows = []
    for tau in taus:
        incremental = avg_margin_inr * tau
        for action in cost_actions_inr:
            _, summary = cost_curve(
                y_true,
                probabilities,
                cost_action_inr=action,
                incremental_margin_inr=incremental,
            )
            rows.append(
                {
                    "assumed_incremental_effect": float(tau),
                    "cost_action_inr": float(action),
                    "avg_margin_inr": float(avg_margin_inr),
                    "incremental_margin_inr": float(incremental),
                    "cost_ratio": float(action / incremental),
                    "theoretical_threshold": summary["theoretical_threshold"],
                    "threshold": summary["threshold"],
                    "intervene_rate": summary["intervene_rate"],
                    "precision": summary["precision"],
                    "recall": summary["recall"],
                    "cost_at_threshold_inr": summary["cost_at_threshold_inr"],
                    "cost_none_inr": summary["cost_none_inr"],
                    "cost_all_inr": summary["cost_all_inr"],
                    "savings_vs_none_inr": summary["savings_vs_none_inr"],
                    "savings_vs_all_inr": summary["savings_vs_all_inr"],
                    "is_base": bool(
                        np.isclose(tau, base_tau) and np.isclose(action, base_cost_action_inr)
                    ),
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# P7.07 — selection rule, fingerprints and the frozen bundle
# ---------------------------------------------------------------------------
#: Simplicity order for breaking PR-AUC ties (earlier = preferred). Ranking gain inside the
#: noise band is not evidence, so the tie-break is declared rather than discovered: a regularised
#: linear model that ties a boosted ensemble is the better artefact to ship and to explain.
SIMPLICITY_ORDER: tuple[str, ...] = (
    "logistic_benchmark",
    "hist_gradient_boosting",
    "lightgbm",
    "xgboost",
)


def choose_final_model(log: pd.DataFrame, *, tolerance: float = 0.002) -> dict[str, Any]:
    """Pick the model to freeze from a tuning log.

    Highest validation PR-AUC, but a candidate within ``tolerance`` of the best counts as tied —
    PR-AUC differences below 0.002 on 4,541 tuning rows are noise, not evidence. Ties break by
    declared simplicity, then by ECE and Brier.
    """
    if log.empty:
        raise ValueError("empty tuning log")
    if "pr_auc" not in log or log["pr_auc"].isna().all():
        raise ValueError("tuning log has no usable PR-AUC")

    best_row = log.loc[log["pr_auc"].idxmax()]
    band = log.loc[log["pr_auc"] >= float(best_row["pr_auc"]) - tolerance].copy()
    order = {name: index for index, name in enumerate(SIMPLICITY_ORDER)}
    band["simplicity_rank"] = band["model"].map(order).fillna(len(order)).astype(int)

    winner = band.sort_values(
        ["simplicity_rank", "ece", "brier"], ascending=[True, True, True]
    ).iloc[0]

    return {
        "model": str(winner["model"]),
        "params": json.loads(winner["params"]),
        "trial": int(winner["trial"]),
        "val_tune": {
            "n": int(winner["n"]),
            "positives": int(winner["positives"]),
            "prevalence": float(winner["prevalence"]),
            "pr_auc": float(winner["pr_auc"]),
            "roc_auc": float(winner["roc_auc"]),
            "brier": float(winner["brier"]),
            "log_loss": float(winner["log_loss"]),
            "ece": float(winner["ece"]),
        },
        "best_in_search": {
            "model": str(best_row["model"]),
            "trial": int(best_row["trial"]),
            "pr_auc": float(best_row["pr_auc"]),
        },
        "pr_auc_gap_to_best": float(best_row["pr_auc"]) - float(winner["pr_auc"]),
        "candidates_in_band": int(len(band)),
        "tolerance": float(tolerance),
        "rule": (
            "highest val_tune PR-AUC within tolerance, then declared simplicity "
            f"({' < '.join(SIMPLICITY_ORDER)}), then lowest ECE, then Brier"
        ),
    }


def package_versions() -> dict[str, str]:
    """Versions of everything that can change a prediction."""
    import platform
    import sys

    import sklearn

    versions = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
    }
    for name in ("lightgbm", "xgboost"):
        try:
            module = __import__(name)
        except ImportError:  # pragma: no cover - optional at runtime
            versions[name] = "not installed"
        else:
            versions[name] = getattr(module, "__version__", "unknown")
    return versions


def sha256_bytes(payload: bytes) -> str:
    """SHA-256 of raw bytes."""
    import hashlib

    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path | str) -> str:
    """SHA-256 of a file on disk."""
    return sha256_bytes(Path(path).read_bytes())


def data_fingerprint(frame: pd.DataFrame, parquet_path: Path | str | None = None) -> dict[str, Any]:
    """Identify the model table two ways: file bytes and content.

    The file hash proves *which* artefact was used; the content hash survives a re-encode by a
    different pandas build, so a reviewer can tell "same data, different file" from "different
    data".
    """
    ordered = frame.sort_values("journey_id")[["journey_id", "converted_within_7d", "split"]]
    content = "\n".join(
        f"{row.journey_id}|{int(row.converted_within_7d)}|{row.split}"
        for row in ordered.itertuples(index=False)
    )
    fingerprint: dict[str, Any] = {
        "rows": int(len(frame)),
        "columns": int(frame.shape[1]),
        "content_sha256": sha256_bytes(content.encode("utf-8")),
        "label": "converted_within_7d",
        "grain": "one row per journey_id",
    }
    if parquet_path is not None and Path(parquet_path).exists():
        fingerprint["parquet_sha256"] = sha256_file(parquet_path)
    return fingerprint


def save_frozen_bundle(
    directory: Path | str,
    *,
    pipeline: Pipeline,
    calibrator: Any,
    threshold: float,
    selection: Mapping[str, Any],
    manifest: Mapping[str, Any],
) -> Path:
    """Write the frozen model, calibrator and manifest, and return the manifest path."""
    import joblib

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    model_path = directory / "model.joblib"
    joblib.dump({"pipeline": pipeline, "calibrator": calibrator}, model_path)

    payload = dict(manifest)
    payload["artefacts"] = {
        "model_joblib": model_path.name,
        "model_joblib_sha256": sha256_file(model_path),
    }
    payload["threshold"] = float(threshold)
    payload["selection"] = dict(selection)

    manifest_path = directory / "model_manifest.json"
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest_path


def load_frozen_bundle(directory: Path | str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Reload the manifest and the fitted objects, verifying the model hash."""
    import joblib

    directory = Path(directory)
    manifest = json.loads((directory / "model_manifest.json").read_text(encoding="utf-8"))
    model_path = directory / manifest["artefacts"]["model_joblib"]

    if sha256_file(model_path) != manifest["artefacts"]["model_joblib_sha256"]:
        raise ValueError(f"{model_path} does not match the manifest hash")

    bundle = joblib.load(model_path)
    return manifest, bundle


def predict_calibrated(
    bundle: Mapping[str, Any],
    rows: pd.DataFrame,
    *,
    features: Sequence[str] = MODEL_FEATURES,
) -> np.ndarray:
    """Calibrated probabilities from a loaded bundle (pipeline + calibrator)."""
    return np.asarray(
        bundle["calibrator"].predict_proba(rows[list(features)])[:, 1], dtype=float
    )
