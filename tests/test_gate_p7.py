"""Gate 7 — a frozen model and threshold, chosen on validation only (PLAN.md P7.08).

Gate 7 requires three things:

1. **Frozen artefacts** — model, calibrator, pipeline, threshold, feature list, seed, package
   versions and data hash, all reachable from ``outputs/models/model_manifest.json``.
2. **Validation-only evidence** — tuning, calibration and the threshold were all chosen on
   validation rows, with the test period never scored.
3. **An untouched test set** — no Phase 7 artefact contains a test row or a test metric.

The strongest test here is not that the files exist, but that reloading the frozen bundle
reproduces the saved validation predictions **exactly**, and that refitting from the manifest alone
reproduces the raw probabilities. A manifest that cannot do that is documentation, not a freeze.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from shopsphere.modelling import (
    CALIBRATION_METHODS,
    LEAKY_JOURNEY_FEATURES,
    LEAKY_SNAPSHOT_FEATURES,
    MODEL_FEATURES,
    SIMPLICITY_ORDER,
    choose_final_model,
    fit_selected,
    load_frozen_bundle,
    predict_calibrated,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
MODELS = ROOT / "outputs" / "models"
PREDICTIONS = ROOT / "outputs" / "predictions"
DQ_LOG = ROOT / "outputs" / "logs" / "data_quality_log.md"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"

PHASE7_TABLES = [
    "phase7_baselines.csv",
    "phase7_nonlinear.csv",
    "phase7_imbalance.csv",
    "phase7_honest_benchmark.csv",
    "phase7_calibration.csv",
    "phase7_cost_curve.csv",
    "phase7_cost_sensitivity.csv",
]


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return pd.read_parquet(CLEAN / "model_table.parquet")


# ---------------------------------------------------------------------------
# Artefacts exist
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", PHASE7_TABLES)
def test_phase7_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 7 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


def test_frozen_artefacts_exist() -> None:
    for path in (
        MODELS / "tuning_log.csv",
        MODELS / "model_manifest.json",
        MODELS / "model.joblib",
        PREDICTIONS / "validation_predictions.parquet",
    ):
        assert path.exists(), f"missing frozen artefact: {path}"
        assert path.stat().st_size > 0, f"empty frozen artefact: {path}"


def test_notebook_exists_and_is_named_for_the_phase() -> None:
    assert (ROOT / "notebooks" / "phase-7-modelling.ipynb").exists()


# ---------------------------------------------------------------------------
# The manifest says everything P7.07 requires
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((MODELS / "model_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def predictions() -> pd.DataFrame:
    return pd.read_parquet(PREDICTIONS / "validation_predictions.parquet")


def test_manifest_carries_every_required_field(manifest: dict) -> None:
    required = {
        "label",
        "grain",
        "prediction_point",
        "features",
        "seed",
        "model",
        "calibration",
        "decision_rule",
        "validation_metrics",
        "data",
        "config",
        "packages",
        "selection_rule",
        "test_set_touched",
        "threshold",
        "artefacts",
    }
    assert required <= set(manifest)


def test_manifest_records_the_freeze_inputs(manifest: dict) -> None:
    assert manifest["label"] == "converted_within_7d"
    assert manifest["grain"] == "one row per journey_id"
    assert manifest["seed"] == 42
    assert manifest["model"]["fit_rows"] == 55_955
    assert manifest["calibration"]["fit_rows"] == 4_541
    assert manifest["calibration"]["method"] in CALIBRATION_METHODS
    assert manifest["config"]["sha256"] and manifest["data"]["content_sha256"]
    for package in ("python", "numpy", "pandas", "scikit_learn"):
        assert package in manifest["packages"]


def test_feature_list_is_the_declared_one_and_carries_no_leak(manifest: dict) -> None:
    assert manifest["features"] == list(MODEL_FEATURES)
    assert manifest["n_features"] == len(MODEL_FEATURES)

    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)
    assert not (banned & set(manifest["features"]))


def test_test_set_is_recorded_as_untouched(manifest: dict) -> None:
    assert manifest["test_set_touched"] is False
    assert manifest["data"]["label"] == "converted_within_7d"
    assert isinstance(manifest["data"]["parquet_sha256"], str)


# ---------------------------------------------------------------------------
# The freeze is real: reload and refit both reproduce the predictions
# ---------------------------------------------------------------------------
def test_model_hash_matches_the_manifest(manifest: dict) -> None:
    from shopsphere.modelling import sha256_file

    model_path = MODELS / manifest["artefacts"]["model_joblib"]
    assert sha256_file(model_path) == manifest["artefacts"]["model_joblib_sha256"]


def test_reloaded_bundle_reproduces_validation_predictions(
    manifest: dict, predictions: pd.DataFrame, frame: pd.DataFrame
) -> None:
    _, bundle = load_frozen_bundle(MODELS)
    validation = frame.loc[frame["split"] == "validation"].sort_values("journey_id")

    reloaded = predict_calibrated(bundle, validation)
    saved = predictions.sort_values("journey_id")["probability_calibrated"].to_numpy()

    assert np.array_equal(reloaded, saved), "the frozen bundle does not reproduce the predictions"


def test_refitting_from_the_manifest_reproduces_the_raw_probabilities(
    manifest: dict, predictions: pd.DataFrame, frame: pd.DataFrame
) -> None:
    """The manifest alone must be enough to rebuild the model (S9)."""
    config = {"model": manifest["model"]["kind"], "params": manifest["model"]["params"]}
    pipeline = fit_selected(frame, config, seed=manifest["seed"])

    validation = frame.loc[frame["split"] == "validation"].sort_values("journey_id")
    rebuilt = pipeline.predict_proba(validation[list(MODEL_FEATURES)])[:, 1]
    saved = predictions.sort_values("journey_id")["probability_raw"].to_numpy()

    assert np.array_equal(rebuilt, saved)
    assert joblib.load(MODELS / "model.joblib")["pipeline"] is not None


def test_predictions_cover_validation_rows_only(predictions: pd.DataFrame, frame) -> None:
    validation_ids = set(frame.loc[frame["split"] == "validation", "journey_id"])

    assert len(predictions) == 9_083
    assert predictions["journey_id"].is_unique
    assert set(predictions["split"]) == {"validation"}
    assert set(predictions["journey_id"]) == validation_ids
    # no test row can be present, because the id sets are equal and disjoint by split
    assert not (set(predictions["journey_id"]) & set(frame.loc[frame["split"] == "test", "journey_id"]))


def test_calibration_was_fitted_on_one_half_and_measured_on_the_other(
    predictions: pd.DataFrame,
) -> None:
    fitted = int(predictions["used_to_fit_calibrator"].sum())

    assert fitted == 4_541
    assert int((~predictions["used_to_fit_calibrator"]).sum()) == 4_542
    assert predictions["probability_calibrated"].between(0.0, 1.0).all()
    # the thresholds in the artefact must be the frozen one, not a per-row re-optimisation
    assert predictions["threshold"].nunique() == 1


# ---------------------------------------------------------------------------
# Threshold, cost curve and sensitivity
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def curve() -> pd.DataFrame:
    return pd.read_csv(TABLES / "phase7_cost_curve.csv")


@pytest.fixture(scope="module")
def sensitivity() -> pd.DataFrame:
    return pd.read_csv(TABLES / "phase7_cost_sensitivity.csv")


def test_threshold_is_a_probability_and_matches_the_curve(
    manifest: dict, curve: pd.DataFrame
) -> None:
    threshold = float(manifest["threshold"])

    assert 0.0 <= threshold <= 1.0
    assert threshold == pytest.approx(manifest["decision_rule"]["break_even_probability"])

    at_threshold = curve.loc[np.isclose(curve["threshold"], threshold)]
    assert len(at_threshold) == 1
    assert at_threshold["cost_inr"].iloc[0] == pytest.approx(curve["cost_inr"].min())


def test_cost_curve_reference_points_match_the_declared_cost_matrix(
    manifest: dict, curve: pd.DataFrame, predictions: pd.DataFrame
) -> None:
    rule = manifest["decision_rule"]
    margin = float(rule["incremental_margin_inr"])
    action = float(rule["cost_action_inr"])

    evaluated = predictions.loc[~predictions["used_to_fit_calibrator"]]
    positives = int(evaluated["converted_within_7d"].sum())
    n_rows = len(evaluated)

    nobody = curve.loc[np.isclose(curve["threshold"], 1.0)].iloc[0]
    everybody = curve.loc[np.isclose(curve["threshold"], 0.0)].iloc[0]

    assert nobody["cost_inr"] == pytest.approx(margin * positives)
    assert everybody["cost_inr"] == pytest.approx(action * n_rows)
    # the chosen rule must beat both reference rules
    assert curve["cost_inr"].min() < nobody["cost_inr"]
    assert curve["cost_inr"].min() < everybody["cost_inr"]


def test_cost_matrix_is_inr_and_internally_consistent(manifest: dict) -> None:
    rule = manifest["decision_rule"]

    assert rule["cost_action_inr"] == pytest.approx(25.0)
    assert rule["assumed_incremental_effect"] == pytest.approx(0.05)
    assert rule["avg_margin_per_order_inr"] == pytest.approx(558.75, abs=5e-3)
    assert rule["incremental_margin_inr"] == pytest.approx(
        rule["avg_margin_per_order_inr"] * rule["assumed_incremental_effect"]
    )
    assert rule["break_even_probability"] == pytest.approx(
        rule["cost_action_inr"] / rule["incremental_margin_inr"]
    )


def test_sensitivity_has_exactly_one_base_case(manifest: dict, sensitivity: pd.DataFrame) -> None:
    assert int(sensitivity["is_base"].sum()) == 1

    base = sensitivity.loc[sensitivity["is_base"]].iloc[0]
    assert base["cost_action_inr"] == pytest.approx(manifest["decision_rule"]["cost_action_inr"])
    assert base["assumed_incremental_effect"] == pytest.approx(
        manifest["decision_rule"]["assumed_incremental_effect"]
    )
    assert base["threshold"] == pytest.approx(manifest["threshold"])
    # the sensitivity grid must span the region where the recommendation flips
    assert (sensitivity["cost_ratio"] < 1).any()
    assert (sensitivity["cost_ratio"] >= 1).any()


def test_sensitivity_obeys_the_break_even(sensitivity: pd.DataFrame) -> None:
    over = sensitivity.loc[sensitivity["cost_ratio"] >= 1]
    under = sensitivity.loc[sensitivity["cost_ratio"] < 1]

    # when contacting costs more than the margin at stake, the rule is "contact nobody"
    assert (over["intervene_rate"] == 0).all()
    assert (over["savings_vs_none_inr"] == 0).all()
    # and when it does not, the rule must earn something
    assert (under["savings_vs_none_inr"] > 0).all()

    arithmetic = sensitivity["cost_none_inr"] - sensitivity["cost_at_threshold_inr"]
    assert np.allclose(sensitivity["savings_vs_none_inr"], arithmetic)


# ---------------------------------------------------------------------------
# Tuning log: every trial recorded, selection rule honoured
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def tuning_log() -> pd.DataFrame:
    return pd.read_csv(MODELS / "tuning_log.csv")


def test_tuning_log_records_every_trial(tuning_log: pd.DataFrame) -> None:
    assert len(tuning_log) == 31
    assert tuning_log["trial"].is_unique
    assert tuning_log["model"].nunique() == 4
    assert set(tuning_log["model"]) == set(SIMPLICITY_ORDER)
    assert tuning_log["pr_auc"].notna().all()
    assert tuning_log["fit_seconds"].notna().all()
    # trial 0 is the untuned benchmark, so the search cannot silently drop it
    assert bool(tuning_log.loc[tuning_log["trial"] == 0, "is_benchmark"].iloc[0]) is True


def test_selected_model_follows_the_declared_rule(
    manifest: dict, tuning_log: pd.DataFrame
) -> None:
    selection = choose_final_model(tuning_log)

    assert selection["model"] == manifest["model"]["kind"]
    assert selection["params"] == manifest["model"]["params"]
    assert selection["pr_auc_gap_to_best"] <= selection["tolerance"] + 1e-12
    assert selection["candidates_in_band"] >= 1
    # the rule itself must be written down in the manifest, not only in the notebook prose
    for model in SIMPLICITY_ORDER:
        assert model in manifest["selection_rule"]


def test_no_phase7_artefact_reports_a_test_metric() -> None:
    for name in PHASE7_TABLES:
        columns = pd.read_csv(TABLES / name, nrows=0).columns
        assert not any("test" in column.lower() for column in columns), name

    predictions_columns = pd.read_parquet(
        PREDICTIONS / "validation_predictions.parquet"
    ).columns
    assert not any("test" in column.lower() for column in predictions_columns)


def test_validation_metrics_are_on_the_holdout_half(manifest: dict) -> None:
    metrics = manifest["validation_metrics"]

    assert metrics["n"] == 4_542
    assert metrics["positives"] == 1_090
    assert "val_eval" in metrics["evaluated_on"]
    assert metrics["prevalence"] == pytest.approx(1_090 / 4_542)
    assert not math.isnan(metrics["brier_calibrated"])


def test_honest_benchmark_is_recorded_in_the_manifest(manifest: dict) -> None:
    honest = manifest["honest_benchmark"]

    assert honest["roc_auc_without_structural_features"] == pytest.approx(0.7589, abs=5e-4)
    assert honest["pr_auc_without_structural_features"] == pytest.approx(0.5054, abs=5e-4)


# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------
def test_freeze_and_assumptions_are_logged() -> None:
    text = DQ_LOG.read_text(encoding="utf-8")

    for dq_id in ("DQ-038", "DQ-039", "DQ-040", "DQ-041"):
        assert f"### {dq_id} |" in text, dq_id


def test_progress_log_records_that_the_test_set_was_not_touched() -> None:
    text = (ROOT / "outputs" / "logs" / "progress_log.md").read_text(encoding="utf-8")

    assert "test set not touched" in text.lower()
    # the header documents the marker; only a dated line would mean it actually happened
    assert re.search(r"^\d{4}-\d{2}-\d{2}.*TEST SET FIRST USED", text, re.MULTILINE) is None


def test_ledger_gains_phase7_numbers_and_stays_unique() -> None:
    ledger = pd.read_csv(LEDGER)

    assert int((ledger["phase"] == 7).sum()) >= 9
    assert ledger["number_id"].is_unique
    assert ledger["description"].is_unique
