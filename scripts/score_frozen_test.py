"""Score the test period once with the frozen Phase 7 artefact (PLAN.md P8.06 / P8.07).

This script is the *only* place in the project that reads ``split == "test"``. It:

1. loads the frozen pipeline, calibrator and threshold from ``outputs/models/`` and verifies the
   model hash against the manifest,
2. scores every test journey exactly once,
3. writes ``outputs/predictions/test_predictions.csv``, ``.parquet`` and
   ``outputs/predictions/decision_threshold.json``,
4. writes a deterministic receipt in ``outputs/audit/`` with the SHA-256 of each output.

Running it twice must produce byte-identical files; that is what P8.07's reproducibility proof
checks. There is no timestamp in any output for exactly that reason.

Usage::

    uv run python scripts/score_frozen_test.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from shopsphere.evaluation import (
    frozen_model_version,
    score_rows,
    sha256_file,
    write_json,
)
from shopsphere.io import load_settings
from shopsphere.logging_utils import set_seed
from shopsphere.modelling import load_frozen_bundle

ROOT = Path(__file__).resolve().parents[1]

#: P8.06 column order, exactly as the plan specifies.
COLUMNS = [
    "journey_id",
    "customer_id",
    "prediction_ts",
    "split",
    "predicted_probability",
    "raw_score",
    "predicted_label",
    "decision_threshold",
    "actual_converted_within_7d",
    "model_version",
    "seed",
]

EXPECTED_TEST_ROWS = 9_275


def main() -> int:
    cfg = load_settings(ROOT / "config" / "settings.yaml")
    set_seed(cfg["seed"])

    models = ROOT / cfg["paths"]["models"]
    predictions_dir = ROOT / cfg["paths"]["predictions"]
    audit_dir = ROOT / cfg["paths"]["audit"]

    manifest, bundle = load_frozen_bundle(models)
    threshold = float(manifest["threshold"])
    version = frozen_model_version(manifest)

    frame = pd.read_parquet(ROOT / cfg["paths"]["clean"] / "model_table.parquet")
    test = frame.loc[frame["split"] == "test"].copy()

    if len(test) != EXPECTED_TEST_ROWS:
        raise SystemExit(
            f"expected {EXPECTED_TEST_ROWS} test journeys, found {len(test)}"
        )
    if not test["journey_id"].is_unique:
        raise SystemExit("test journeys are not unique by journey_id")

    scored = score_rows(bundle, test, threshold=threshold, model_version=version)
    scored = scored.rename(columns={"converted_within_7d": "actual_converted_within_7d"})
    scored["seed"] = int(cfg["seed"])

    predictions = scored[COLUMNS].sort_values("journey_id").reset_index(drop=True)

    csv_path = predictions_dir / "test_predictions.csv"
    parquet_path = predictions_dir / "test_predictions.parquet"
    predictions.to_csv(csv_path, index=False, float_format="%.10f")
    predictions.to_parquet(parquet_path, index=False)

    threshold_payload = {
        "decision_threshold": threshold,
        "model_version": version,
        "model_joblib_sha256": manifest["artefacts"]["model_joblib_sha256"],
        "calibration_method": manifest["calibration"]["method"],
        "chosen_on": "val_eval (later half of validation), Phase 7 P7.06",
        "cost_action_inr": manifest["decision_rule"]["cost_action_inr"],
        "incremental_margin_inr": manifest["decision_rule"]["incremental_margin_inr"],
        "break_even_probability": manifest["decision_rule"]["break_even_probability"],
        "retuned_on_test": False,
        "seed": int(cfg["seed"]),
    }
    threshold_path = predictions_dir / "decision_threshold.json"
    write_json(threshold_path, threshold_payload)

    receipt = {
        "phase": 8,
        "items": ["P8.06", "P8.07"],
        "split_scored": "test",
        "model_version": version,
        "model_joblib_sha256": manifest["artefacts"]["model_joblib_sha256"],
        "threshold_retuned_on_test": False,
        "decision_threshold": threshold,
        "rows": int(len(predictions)),
        "positives": int(predictions["actual_converted_within_7d"].sum()),
        "customers": int(predictions["customer_id"].nunique()),
        "flagged": int(predictions["predicted_label"].sum()),
        "seed": int(cfg["seed"]),
        "outputs": {
            "test_predictions.csv": sha256_file(csv_path),
            "test_predictions.parquet": sha256_file(parquet_path),
            "decision_threshold.json": sha256_file(threshold_path),
        },
    }
    receipt_path = write_json(audit_dir / "phase8_scoring_receipt.json", receipt)

    print(f"model version      : {version}")
    print(f"decision threshold : {threshold:.6f} (from the manifest, not re-tuned)")
    print(f"test rows          : {len(predictions):,} | positives {receipt['positives']:,} "
          f"| customers {receipt['customers']:,} | flagged {receipt['flagged']:,}")
    for name, digest in receipt["outputs"].items():
        print(f"  sha256 {name:<26} {digest[:16]}...")
    print(f"receipt            : {receipt_path.relative_to(ROOT)}")
    print(f"receipt sha256      : {sha256_file(receipt_path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
