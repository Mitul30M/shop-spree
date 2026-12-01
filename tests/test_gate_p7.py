"""Gate 7 — frozen model, calibrator and threshold (PLAN.md P7.08).

Gate 7 requires frozen artefacts and a threshold chosen on validation only, with the test
set untouched. These tests read the artefacts from disk and prove that a reload reproduces
the validation probabilities exactly.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from shopsphere.modelling import (
    MODEL_FEATURES,
    TUNING_MODELS,
    development_rows,
    load_frozen_artifacts,
    sha256_array,
    sha256_file,
    time_ordered_validation_split,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "cleaned"
TABLES = ROOT / "outputs" / "tables"
MODELS = ROOT / "outputs" / "models"
DQ_LOG = ROOT / "outputs" / "logs" / "data_quality_log.md"
LEDGER = ROOT / "outputs" / "logs" / "numbers_ledger.csv"
PLAN = ROOT / "docs" / "plan" / "plan.MD"

N_TRIALS_PER_MODEL = 8


@pytest.fixture(scope="module")
def frame() -> pd.DataFrame:
    return pd.read_parquet(CLEAN / "model_table.parquet")


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((MODELS / "model_manifest.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Artefacts exist
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "name",
    [
        "tuning_log.csv",
        "model_manifest.json",
        "model_pipeline.joblib",
        "calibrator.joblib",
        "decision_threshold.json",
        "feature_list.json",
        "validation_predictions.parquet",
        "phase7_threshold_summary.json",
        "phase7_best_config.json",
    ],
)
def test_model_artifact_exists(name: str) -> None:
    path = MODELS / name
    assert path.exists(), f"run the Phase 7 notebook: {path}"
    assert path.stat().st_size > 0


@pytest.mark.parametrize(
    "name",
    [
        "phase7_calibration.csv",
        "phase7_reliability.csv",
        "phase7_cost_curve.csv",
        "phase7_threshold_summary.csv",
        "phase7_threshold_sensitivity.csv",
    ],
)
def test_phase7_table_exists(name: str) -> None:
    path = TABLES / name
    assert path.exists(), f"run the Phase 7 notebook: {path}"
    assert len(pd.read_csv(path)) > 0


# ---------------------------------------------------------------------------
# P7.04 — tuning log
# ---------------------------------------------------------------------------
def test_tuning_log_records_every_trial() -> None:
    log = pd.read_csv(MODELS / "tuning_log.csv")

    assert len(log) == 1 + N_TRIALS_PER_MODEL * len(TUNING_MODELS)
    assert set(log["model"]) == {"logistic_benchmark", *TUNING_MODELS}
    assert log.loc[log["is_benchmark"], "model"].tolist() == ["logistic_benchmark"]
    assert (log.loc[~log["is_benchmark"]].groupby("model").size() == N_TRIALS_PER_MODEL).all()
    # every trial is scored on the earlier validation half only
    assert (log["n"] == 4_541).all()
    # parameters are real JSON objects
    assert all(isinstance(json.loads(params), dict) for params in log["params"])


def test_selected_model_is_the_tuning_winner(manifest: dict) -> None:
    log = pd.read_csv(MODELS / "tuning_log.csv")
    winner = log.sort_values(["pr_auc", "brier", "log_loss"], ascending=[False, True, True]).iloc[0]

    assert manifest["selected_model"] == winner["model"]
    assert manifest["selected_params"] == json.loads(winner["params"])


# ---------------------------------------------------------------------------
# P7.05 — calibration
# ---------------------------------------------------------------------------
def test_calibration_compares_both_methods(manifest: dict) -> None:
    table = pd.read_csv(TABLES / "phase7_calibration.csv").set_index("method")

    assert set(table.index) == {"isotonic", "sigmoid"}
    assert table["ece_after"].between(0, 1).all()
    # The chosen method must be the best-calibrated one and must not worsen Brier. The other
    # method is allowed to fail: isotonic over-fits the small validation half.
    assert manifest["calibration_method"] == table["brier_after"].idxmin()
    chosen = table.loc[manifest["calibration_method"]]
    assert chosen["brier_after"] <= chosen["brier_before"] + 1e-9


def test_reliability_table_covers_before_and_after() -> None:
    reliability = pd.read_csv(TABLES / "phase7_reliability.csv")

    assert set(reliability["stage"]) == {"before", "after"}
    assert (reliability["weight"] > 0).all()


# ---------------------------------------------------------------------------
# P7.06 — business-cost threshold
# ---------------------------------------------------------------------------
def test_threshold_is_internal_and_beats_the_extremes() -> None:
    summary = json.loads((MODELS / "phase7_threshold_summary.json").read_text(encoding="utf-8"))

    assert 0.0 < summary["threshold"] < 1.0
    assert summary["intervened"] > 0
    assert summary["cost_at_threshold_inr"] <= summary["cost_none_inr"] + 1e-6
    assert summary["cost_at_threshold_inr"] <= summary["cost_all_inr"] + 1e-6
    assert summary["savings_vs_none_inr"] >= 0
    assert summary["avg_margin_inr"] > 0


def test_sensitivity_has_exactly_one_base_case() -> None:
    sensitivity = pd.read_csv(TABLES / "phase7_threshold_sensitivity.csv")

    assert int(sensitivity["is_base"].sum()) == 1
    assert sensitivity["threshold"].between(0.0, 1.0).all()
    assert (sensitivity["cost_ratio"] > 0).all()


# ---------------------------------------------------------------------------
# P7.07 — frozen bundle
# ---------------------------------------------------------------------------
def test_manifest_records_provenance(manifest: dict) -> None:
    required = {
        "model_version",
        "seed",
        "selected_model",
        "calibration_method",
        "decision_threshold",
        "features",
        "package_versions",
        "config_sha256",
        "data_sha256",
        "validation_prediction_sha256",
        "test_set_touched",
        "artifacts",
    }
    assert required <= set(manifest)
    assert manifest["seed"] == 42
    assert manifest["test_set_touched"] is False
    assert manifest["features"] == list(MODEL_FEATURES)
    assert manifest["n_features"] == len(MODEL_FEATURES)
    assert manifest["calibration_method"] in {"isotonic", "sigmoid"}
    assert len(manifest["config_sha256"]) == 64
    assert len(next(iter(manifest["data_sha256"].values()))) == 64
    assert manifest["package_versions"]["python"]


def test_threshold_and_feature_files_agree_with_manifest(manifest: dict) -> None:
    threshold = json.loads((MODELS / "decision_threshold.json").read_text(encoding="utf-8"))
    features = json.loads((MODELS / "feature_list.json").read_text(encoding="utf-8"))

    assert threshold["decision_threshold"] == pytest.approx(manifest["decision_threshold"])
    assert features["features"] == manifest["features"]


def test_artifact_hashes_match_manifest(manifest: dict) -> None:
    for name, expected in manifest["artifacts"].items():
        assert sha256_file(MODELS / name) == expected, name


def test_reload_reproduces_validation_predictions_exactly(frame, manifest) -> None:
    loaded = load_frozen_artifacts(MODELS)
    validation = development_rows(frame, "validation")
    _, val_eval = time_ordered_validation_split(validation, fraction=0.5)

    reloaded = np.asarray(
        loaded["calibrator"].predict_proba(val_eval[loaded["features"]])[:, 1], dtype=float
    )
    saved = pd.read_parquet(MODELS / "validation_predictions.parquet")

    assert loaded["threshold"] == pytest.approx(manifest["decision_threshold"])
    assert saved["journey_id"].tolist() == val_eval["journey_id"].tolist()
    np.testing.assert_array_equal(reloaded, saved["predicted_probability"].to_numpy())
    assert sha256_array(reloaded) == manifest["validation_prediction_sha256"]
    assert saved["predicted_label"].tolist() == (reloaded >= loaded["threshold"]).astype(int).tolist()


# ---------------------------------------------------------------------------
# Test-set discipline (S8)
# ---------------------------------------------------------------------------
def test_no_phase7_artefact_reports_a_test_score() -> None:
    for name in (
        "phase7_calibration.csv",
        "phase7_reliability.csv",
        "phase7_cost_curve.csv",
        "phase7_threshold_summary.csv",
        "phase7_threshold_sensitivity.csv",
    ):
        columns = pd.read_csv(TABLES / name, nrows=0).columns
        assert not any("test" in column.lower() for column in columns), name

    log = pd.read_csv(MODELS / "tuning_log.csv", nrows=0)
    assert not any("test" in column.lower() for column in log.columns)


# ---------------------------------------------------------------------------
# Checklist, logs and ledger
# ---------------------------------------------------------------------------
def test_plan_items_are_ticked() -> None:
    text = PLAN.read_text(encoding="utf-8")
    for item in ("P7.04", "P7.05", "P7.06", "P7.07", "P7.08"):
        assert f"- [x] **{item}**" in text, f"{item} is not ticked in PLAN.md"


def test_dq_log_records_phase7_decisions() -> None:
    text = DQ_LOG.read_text(encoding="utf-8")
    for dq_id in ("DQ-035", "DQ-036", "DQ-037", "DQ-038"):
        assert f"### {dq_id} |" in text, dq_id


def test_ledger_contains_phase7_numbers() -> None:
    ledger = pd.read_csv(LEDGER)
    assert int((ledger["phase"] == 7).sum()) >= 5
    assert ledger["number_id"].is_unique


def test_training_tests_exist() -> None:
    assert (ROOT / "tests" / "test_training.py").exists()
