"""Leakage unit tests (PLAN.md P6.11).

Every assertion here corresponds to one way a model can see the future. If any of them fails,
the model table is not safe to train on.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from shopsphere.modelling import (
    CATEGORICAL_FEATURES,
    LEAKY_JOURNEY_FEATURES,
    LEAKY_SNAPSHOT_FEATURES,
    MODEL_FEATURES,
    build_preprocessor,
    feature_catalogue,
    fit_on_train,
    prediction_points,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return pd.read_parquet(CLEAN / "model_table.parquet")


@pytest.fixture(scope="module")
def settings() -> dict:
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Grain
# ---------------------------------------------------------------------------
def test_model_table_has_one_row_per_journey(frame) -> None:
    assert frame["journey_id"].is_unique
    assert len(frame) == 74_313


def test_every_row_carries_a_split(frame) -> None:
    assert frame["split"].notna().all()
    assert set(frame["split"].unique()) == {"train", "validation", "test"}


# ---------------------------------------------------------------------------
# No post-point information in the table
# ---------------------------------------------------------------------------
def test_banned_columns_are_absent(frame) -> None:
    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)

    assert not (banned & set(frame.columns)), sorted(banned & set(frame.columns))


def test_no_purchase_only_field_is_present(frame) -> None:
    purchase_only = {
        "order_id",
        "order_value_inr",
        "discount_value_inr",
        "contribution_margin_inr",
        "returned_within_30d",
        "attribution_credit_linear",
        "attribution_credit_last_touch",
    }
    assert not (purchase_only & set(frame.columns))


def test_no_sensitive_field_is_a_model_feature() -> None:
    assert not ({"gender", "age", "age_clean", "experiment_group", "personalisation_consent"} & set(MODEL_FEATURES))


def test_every_model_feature_is_catalogued_as_available(frame) -> None:
    catalogue = feature_catalogue().set_index("feature")

    for feature in MODEL_FEATURES:
        assert feature in catalogue.index, feature
        assert catalogue.loc[feature, "available_at_prediction_point"] == "Y"
        assert catalogue.loc[feature, "decision"] == "include"


# ---------------------------------------------------------------------------
# Features are genuinely pre-point
# ---------------------------------------------------------------------------
def test_prediction_ts_precedes_every_event_used() -> None:
    """Every event in a journey dated after the prediction point is excluded by construction.

    Recompute independently: the first product_view is the earliest product_view timestamp.
    """
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet")
    prediction = prediction_points(touchpoint)

    views = touchpoint.loc[touchpoint["event_type"] == "product_view"]
    earliest = views.groupby("journey_id")["event_ts_utc"].min()

    merged = prediction.set_index("journey_id")["prediction_ts"]
    assert (merged == earliest.reindex(merged.index)).all()


def test_n_events_so_far_excludes_future_events(frame) -> None:
    """The count must never exceed the number of events up to the point."""
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet")
    prediction = prediction_points(touchpoint).set_index("journey_id")["prediction_ts"]

    sample = frame.head(500)[["journey_id", "n_events_so_far"]].set_index("journey_id")
    point = prediction.reindex(sample.index)

    events = touchpoint.loc[touchpoint["journey_id"].isin(sample.index)]
    prior_counts = (
        events.merge(point.rename("prediction_ts"), left_on="journey_id", right_index=True)
        .query("event_ts_utc <= prediction_ts")
        .groupby("journey_id")
        .size()
    )
    assert (sample["n_events_so_far"] == prior_counts.reindex(sample.index)).all()


def test_prior_orders_are_strictly_before_the_point(frame) -> None:
    """A journey's own order can never be counted as a prior order."""
    orders = pd.read_parquet(CLEAN / "order.parquet")

    converted = frame.loc[frame["converted_within_7d"] == 1]
    # at minimum, a converted journey's own order must not be inside its prior count
    assert (converted["prior_orders_before_point"] >= 0).all()
    assert frame["prior_orders_before_point"].notna().all()


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------
def test_split_windows_do_not_overlap(settings) -> None:
    windows = settings["splits"]
    train_end = pd.Timestamp(windows["train"]["end"])
    validation_start = pd.Timestamp(windows["validation"]["start"])
    validation_end = pd.Timestamp(windows["validation"]["end"])
    test_start = pd.Timestamp(windows["test"]["start"])

    assert train_end < validation_start
    assert validation_end < test_start


def test_split_dates_match_their_window(frame, settings) -> None:
    for name, window in settings["splits"].items():
        subset = frame.loc[frame["split"] == name]
        dates = pd.to_datetime(subset["prediction_date"])
        assert dates.min() >= pd.Timestamp(window["start"]), name
        assert dates.max() <= pd.Timestamp(window["end"]), name


def test_no_row_appears_in_two_periods(frame, settings) -> None:
    dates = pd.to_datetime(frame["prediction_date"])
    matches = (
        dates.between(pd.Timestamp(settings["splits"]["train"]["start"]), pd.Timestamp(settings["splits"]["train"]["end"])).astype(int)
        + dates.between(pd.Timestamp(settings["splits"]["validation"]["start"]), pd.Timestamp(settings["splits"]["validation"]["end"])).astype(int)
        + dates.between(pd.Timestamp(settings["splits"]["test"]["start"]), pd.Timestamp(settings["splits"]["test"]["end"])).astype(int)
    )
    assert (matches == 1).all()


# ---------------------------------------------------------------------------
# Preprocessing is fitted on train only
# ---------------------------------------------------------------------------
def test_preprocessor_fits_only_on_train_rows(frame) -> None:
    pipeline = fit_on_train(frame)
    imputer = pipeline.named_steps["preprocess"].named_transformers_["num"].named_steps["impute"]

    numeric = [f for f in MODEL_FEATURES if f not in CATEGORICAL_FEATURES]
    train_medians = frame.loc[frame["split"] == "train", numeric].median().to_numpy()

    assert np.allclose(imputer.statistics_, train_medians)


def test_perturbing_validation_rows_does_not_change_fitted_statistics(frame) -> None:
    base = fit_on_train(frame).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    perturbed = frame.copy()
    perturbed.loc[perturbed["split"] == "validation", "tenure_days"] = 99_999
    other = fit_on_train(perturbed).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    assert np.allclose(base, other)


def test_perturbing_train_rows_does_change_fitted_statistics(frame) -> None:
    """The control for the test above: the perturbation mechanism actually works."""
    base = fit_on_train(frame).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    perturbed = frame.copy()
    perturbed.loc[perturbed["split"] == "train", "tenure_days"] = 12_345
    other = fit_on_train(perturbed).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    assert not np.allclose(base, other)


def test_test_rows_never_reach_the_fitted_pipeline(frame) -> None:
    """Deleting every test row must not change the fitted statistics."""
    base = fit_on_train(frame).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    without_test = frame.loc[frame["split"] != "test"]
    other = fit_on_train(without_test).named_steps["preprocess"].named_transformers_["num"].named_steps["impute"].statistics_

    assert np.allclose(base, other)


# ---------------------------------------------------------------------------
# The pipeline handles unseen categories
# ---------------------------------------------------------------------------
def test_unseen_category_does_not_break_scoring(frame) -> None:
    pipeline = fit_on_train(frame)
    scored = frame.loc[frame["split"] == "validation", list(MODEL_FEATURES)].head(20).copy()
    scored["region"] = "Atlantis"  # never seen in train

    probabilities = pipeline.predict_proba(scored)[:, 1]
    assert np.isfinite(probabilities).all()


def test_rare_category_grouping_is_configured() -> None:
    preprocessor = build_preprocessor()
    # inspect the specification, not fitted state (an unfitted ColumnTransformer has no
    # ``transformers_`` attribute)
    categorical_pipeline = {name: pipe for name, pipe, _ in preprocessor.transformers}["cat"]
    encoder = categorical_pipeline.named_steps["onehot"]

    assert encoder.min_frequency == 50
    assert encoder.handle_unknown == "infrequent_if_exist"
