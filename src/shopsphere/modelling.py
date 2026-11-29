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

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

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
    """
    y_true = np.asarray(y_true)
    scores = np.asarray(scores)
    groups = np.asarray(groups)

    point = float(roc_auc_score(y_true, scores))
    frame = pd.DataFrame({"y": y_true, "score": scores, "group": groups})
    unique_groups = frame["group"].dropna().unique()

    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(n_boot):
        sample = rng.choice(unique_groups, size=len(unique_groups), replace=True)
        picked = pd.concat([frame.loc[frame["group"] == g] for g in sample])
        if picked["y"].nunique() < 2:
            continue
        draws.append(roc_auc_score(picked["y"], picked["score"]))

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
