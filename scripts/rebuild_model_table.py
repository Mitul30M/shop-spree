"""Rebuild the clean relational tables and the Phase 6 model table from raw inputs.

The raw workbooks and derived parquet files are git-ignored (ADR-001), so a fresh
checkout has to regenerate them. This script runs the existing pipeline in order:

    raw .xlsx -> data/interim/*.parquet -> data/cleaned/*.parquet -> model_table.parquet

It never writes to ``data/raw`` (S14) and asserts the documented grain of the model
table before exiting. Run from the repository root::

    uv run python scripts/rebuild_model_table.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from shopsphere.clean import build_clean_tables  # noqa: E402
from shopsphere.io import load_all, load_settings, validate_shapes  # noqa: E402
from shopsphere.modelling import (  # noqa: E402
    LEAKY_JOURNEY_FEATURES,
    LEAKY_SNAPSHOT_FEATURES,
    model_table,
)

EXPECTED_ROWS = 74_313
EXPECTED_SPLITS = {"train": 55_955, "validation": 9_083, "test": 9_275}


def main() -> int:
    cfg = load_settings(ROOT / "config" / "settings.yaml")

    print("1/4 loading raw workbooks -> data/interim")
    frames = load_all(cfg)
    validate_shapes(frames, cfg)

    print("2/4 building clean tables -> data/cleaned")
    clean = build_clean_tables(frames, settings=cfg)
    for name, path in clean["written"].items():
        print(f"    {name:<22} {len(clean[name]):>7,} -> {path.relative_to(ROOT)}")

    print("3/4 building the model table")
    frame, _ = model_table(
        clean["touchpoint"],
        clean["journey"],
        clean["order"],
        clean["customer_dim"],
        clean["calendar"],
        clean["campaign_day"],
        cfg["splits"],
    )
    output = ROOT / cfg["paths"]["clean"] / "model_table.parquet"
    frame.to_parquet(output, index=False)

    print("4/4 validating")
    assert len(frame) == EXPECTED_ROWS, f"model table has {len(frame):,} rows"
    assert frame["journey_id"].is_unique, "model table is not one row per journey"
    counts = frame["split"].value_counts().to_dict()
    assert counts == EXPECTED_SPLITS, f"split counts {counts}"

    banned = set(LEAKY_SNAPSHOT_FEATURES) | set(LEAKY_JOURNEY_FEATURES)
    assert not (banned & set(frame.columns)), f"banned columns present: {banned & set(frame.columns)}"

    prevalence = frame.groupby("split")["converted_within_7d"].mean().round(4).to_dict()
    print(f"    wrote {output.relative_to(ROOT)}: {len(frame):,} rows, {frame.shape[1]} columns")
    print(f"    splits {counts}")
    print(f"    prevalence {prevalence}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
