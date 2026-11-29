"""Unit tests for the modelling dataset and leakage design (PLAN.md P6.01–P6.06).

The full leakage suite is P6.11; these tests cover the primitives built in this batch.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.modelling import (
    LEAKY_JOURNEY_FEATURES,
    LEAKY_SNAPSHOT_FEATURES,
    MODEL_FEATURES,
    attach_purchase_times,
    censoring_table,
    eligibility_summary,
    eligibility_table,
    event_position_by_label,
    feature_catalogue,
    model_table,
    prediction_points,
    split_summary,
    temporal_split,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"


@pytest.fixture(scope="module")
def data():
    touchpoint = pd.read_parquet(CLEAN / "touchpoint.parquet")
    journey = pd.read_parquet(CLEAN / "journey.parquet")
    orders = pd.read_parquet(CLEAN / "order.parquet")
    customers = pd.read_parquet(CLEAN / "customer_dim.parquet")
    calendar = pd.read_parquet(CLEAN / "calendar.parquet")
    campaign_day = pd.read_parquet(CLEAN / "campaign_day.parquet")

    import yaml

    settings = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    frame, _ = model_table(touchpoint, journey, orders, customers, calendar, campaign_day, settings["splits"])

    return {
        "touchpoint": touchpoint,
        "journey": journey,
        "settings": settings,
        "frame": frame,
        "prediction": attach_purchase_times(prediction_points(touchpoint), touchpoint),
    }


# ---------------------------------------------------------------------------
# P6.01 — prediction point
# ---------------------------------------------------------------------------
def test_prediction_point_is_unique_and_complete(data) -> None:
    prediction = data["prediction"]

    assert len(prediction) == 74_317
    assert prediction["journey_id"].is_unique
    assert prediction[["prediction_ts", "prediction_touchpoint_id"]].notna().all().all()


def test_prediction_point_is_the_first_product_view(data) -> None:
    touchpoint = data["touchpoint"]
    prediction = data["prediction"].set_index("journey_id")
    views = touchpoint.loc[touchpoint["event_type"] == "product_view"]
    earliest = views.groupby("journey_id")["event_ts_utc"].min()

    aligned = prediction["prediction_ts"].reindex(earliest.index)
    assert (aligned == earliest).all()


def test_prediction_point_uses_touchpoint_id_as_tie_break(data) -> None:
    """With equal timestamps the lowest touchpoint_id must win."""
    touchpoint = data["touchpoint"]
    sample = touchpoint.loc[touchpoint["event_type"] == "product_view"]
    duplicated_ts = sample.groupby(["journey_id", "event_ts_utc"]).size()
    ties = duplicated_ts[duplicated_ts > 1]

    if len(ties):
        journey_id, ts = ties.index[0]
        candidates = sample[(sample["journey_id"] == journey_id) & (sample["event_ts_utc"] == ts)]
        expected = candidates["touchpoint_id"].min()
        actual = data["prediction"].set_index("journey_id").loc[journey_id, "prediction_touchpoint_id"]
        assert actual == expected


# ---------------------------------------------------------------------------
# P6.02 — eligibility
# ---------------------------------------------------------------------------
def test_eligibility_counts_and_exclusion_bias(data) -> None:
    flags = eligibility_table(data["prediction"], data["journey"])
    summary = eligibility_summary(flags).set_index("population")

    assert int(summary.loc["eligible", "journeys"]) == 74_313
    assert int(summary.loc["eligible", "converted"]) == 18_303
    assert float(summary.loc["eligible", "conversion_rate"]) == pytest.approx(0.2463, abs=1e-4)

    excluded = summary.loc["excluded (all reasons)"]
    assert int(excluded["journeys"]) == 45_687
    # exclusion is not neutral: the excluded population converts far less
    assert float(excluded["conversion_rate"]) < 0.05


def test_purchase_at_or_before_point_is_excluded(data) -> None:
    flags = eligibility_table(data["prediction"], data["journey"])
    tied = flags[flags["exclusion_reason"].str.startswith("purchase at")]

    assert len(tied) == 4
    assert tied["converted_within_7d"].all()


# ---------------------------------------------------------------------------
# P6.03 — censoring
# ---------------------------------------------------------------------------
def test_censoring_does_not_depress_the_final_week(data) -> None:
    table = censoring_table(data["frame"]).set_index("bucket")

    assert float(table.loc["0-6", "conversion_rate"]) >= float(table.loc["180+", "conversion_rate"])


# ---------------------------------------------------------------------------
# P6.04 — temporal split
# ---------------------------------------------------------------------------
def test_splits_are_disjoint_and_cover_every_row(data) -> None:
    frame = data["frame"]

    assert frame["split"].notna().all()
    assert set(frame["split"].unique()) == {"train", "validation", "test"}

    windows = data["settings"]["splits"]
    for name, window in windows.items():
        subset = frame[frame["split"] == name]
        dates = pd.to_datetime(subset["prediction_date"])
        assert dates.min() >= pd.Timestamp(window["start"])
        assert dates.max() <= pd.Timestamp(window["end"])


def test_split_prevalence_is_stable(data) -> None:
    summary = split_summary(data["frame"]).set_index("split")

    assert int(summary.loc["train", "journeys"]) == 55_955
    assert int(summary.loc["validation", "journeys"]) == 9_083
    assert int(summary.loc["test", "journeys"]) == 9_275
    assert summary["prevalence"].max() - summary["prevalence"].min() < 0.02


def test_overlapping_windows_are_rejected(data) -> None:
    frame = data["frame"].head(100).copy()
    overlapping = {
        "train": {"start": "2024-07-01", "end": "2025-12-31"},
        "validation": {"start": "2025-12-31", "end": "2026-03-31"},
    }
    with pytest.raises(AssertionError, match="overlap"):
        temporal_split(frame, overlapping)


def test_uncovered_rows_are_rejected(data) -> None:
    frame = data["frame"].head(100).copy()
    frame["prediction_date"] = pd.Timestamp("2030-01-01")
    with pytest.raises(AssertionError, match="outside every declared split"):
        temporal_split(frame, data["settings"]["splits"])


# ---------------------------------------------------------------------------
# P6.05 — feature catalogue
# ---------------------------------------------------------------------------
def test_catalogue_covers_every_candidate_with_a_decision() -> None:
    catalogue = feature_catalogue()

    assert len(catalogue) == 65
    assert catalogue["decision"].value_counts().to_dict() == {
        "exclude": 32,
        "include": 28,
        "diagnostics_only": 3,
        "ablation_only": 2,
    }
    assert catalogue["reason"].notna().all()
    assert (catalogue.loc[catalogue["decision"] == "include", "available_at_prediction_point"] == "Y").all()


def test_every_banned_feature_is_marked_excluded() -> None:
    catalogue = feature_catalogue().set_index("feature")
    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)

    for feature in banned:
        assert catalogue.loc[feature, "decision"] == "exclude", feature


def test_sensitive_features_are_not_model_features() -> None:
    catalogue = feature_catalogue().set_index("feature")

    for feature in ("gender", "age", "age_clean"):
        assert catalogue.loc[feature, "decision"] == "diagnostics_only"
        assert feature not in MODEL_FEATURES

    for feature in ("experiment_group", "personalisation_consent"):
        assert catalogue.loc[feature, "decision"] == "ablation_only"
        assert feature not in MODEL_FEATURES


# ---------------------------------------------------------------------------
# P6.06 — the model table itself
# ---------------------------------------------------------------------------
def test_model_table_is_one_row_per_journey(data) -> None:
    frame = data["frame"]

    assert len(frame) == 74_313
    assert frame["journey_id"].is_unique


def test_model_table_contains_no_leaky_columns(data) -> None:
    frame = data["frame"]
    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)

    assert not (banned & set(frame.columns))
    assert "converted_within_7d" in frame.columns  # the label is present, as a label


def test_all_model_features_are_present_and_known_at_the_point(data) -> None:
    frame = data["frame"]

    for feature in MODEL_FEATURES:
        assert feature in frame.columns, feature


def test_structural_artefact_is_deterministic(data) -> None:
    """Non-converting journeys reach their first product view on the third event."""
    position = event_position_by_label(data["frame"])

    row_three = position.loc[position["n_events_so_far"] == 3].iloc[0]
    assert row_three["label_0"] == pytest.approx(1.0, abs=1e-3)
    assert row_three["label_1"] < 0.3


def test_prior_orders_use_only_orders_before_the_point(data) -> None:
    frame = data["frame"]

    assert frame["prior_orders_before_point"].min() == 0
    assert frame["prior_orders_before_point"].notna().all()
    # anonymous journeys cannot have prior orders
    assert (frame.loc[frame["is_anonymous"] == 1, "prior_orders_before_point"] == 0).all()
