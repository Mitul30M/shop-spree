"""Raw ingestion and interim parquet conversion (PLAN.md P0.07 / P0.08).

Loads each source workbook exactly once, writes ``data/interim/raw_<table>.parquet``
with **no cleaning at all** — no deduplication, no normalisation, no type coercion
beyond what pandas infers from the Excel cell types. Text stays text.

Run from the repository root::

    uv run python -m shopsphere.io
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"

SERIALISATION_AUDIT = PROJECT_ROOT / "outputs" / "audit" / "interim_serialisation.csv"


def load_settings(path: Path | str | None = None) -> dict[str, Any]:
    """Load and return ``config/settings.yaml`` as a dictionary."""
    settings_path = Path(path) if path is not None else SETTINGS_PATH
    with settings_path.open(encoding="utf-8") as handle:
        settings = yaml.safe_load(handle)
    if not isinstance(settings, dict):
        raise ValueError(f"{settings_path} did not parse to a mapping")
    return settings


def _resolve(relative: str | Path) -> Path:
    """Resolve a settings path against the repository root."""
    return PROJECT_ROOT / Path(relative)


def raw_file(table: str, settings: dict[str, Any] | None = None) -> Path:
    """Return the path of the raw workbook for ``table``."""
    cfg = settings or load_settings()
    try:
        name = cfg["tables"][table]
    except KeyError as exc:
        raise KeyError(f"Unknown table {table!r}; known: {sorted(cfg['tables'])}") from exc
    return _resolve(cfg["paths"]["raw"]) / name


def read_raw(table: str, settings: dict[str, Any] | None = None) -> pd.DataFrame:
    """Read the ``in`` sheet of a raw workbook without modifying it."""
    cfg = settings or load_settings()
    path = raw_file(table, cfg)
    if not path.exists():
        raise FileNotFoundError(f"Raw file missing: {path}")
    # pandas keeps Excel text cells as strings and date cells as datetimes.
    # No dtype overrides: this stage must not clean or coerce.
    return pd.read_excel(path, sheet_name="in")


def interim_file(table: str, settings: dict[str, Any] | None = None) -> Path:
    """Return the destination parquet path for ``table``."""
    cfg = settings or load_settings()
    return _resolve(cfg["paths"]["interim"]) / f"raw_{table}.parquet"


def _as_text(value: object) -> str | None:
    """Serialise a scalar for parquet without inventing information.

    Strings are kept byte-for-byte; datetimes become naive ISO-8601 (no ``Z``),
    because the workbook gives no timezone for those cells.
    """
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    return str(value)


def serialise_object_columns(frame: pd.DataFrame, table: str) -> list[dict[str, Any]]:
    """Make mixed object columns parquet-safe, returning what was converted.

    Only mixed ``str``/``datetime`` columns are touched. Any other mix raises, so
    an unexpected type problem is never silently coerced.
    """
    changes: list[dict[str, Any]] = []
    for column in frame.columns:
        series = frame[column]
        if not (series.dtype == object or pd.api.types.is_string_dtype(series)):
            continue
        non_null = series.dropna()
        if non_null.empty:
            continue
        kinds = {type(value).__name__ for value in non_null}
        if kinds <= {"str"}:
            continue
        if not kinds <= {"str", "datetime", "Timestamp"}:
            raise TypeError(
                f"{table}.{column} has unsupported mixed types {sorted(kinds)}"
            )
        n_datetime = sum(
            isinstance(value, (datetime, pd.Timestamp)) for value in non_null
        )
        frame[column] = series.map(_as_text).astype("string")
        changes.append(
            {
                "table": table,
                "column": column,
                "rows_total": len(series),
                "non_null_values": len(non_null),
                "datetime_values": n_datetime,
                "text_values": len(non_null) - n_datetime,
                "action": "datetime -> naive ISO-8601 text (no timezone suffix)",
            }
        )
    return changes


def _write_serialisation_audit(rows: list[dict[str, Any]]) -> None:
    """Write the serialisation audit table (overwritten on each full run)."""
    if not rows:
        return
    SERIALISATION_AUDIT.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with SERIALISATION_AUDIT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_interim(
    table: str,
    frame: pd.DataFrame,
    settings: dict[str, Any] | None = None,
    *,
    serialise: bool = True,
) -> Path:
    """Write ``frame`` to parquet unchanged and return the path."""
    cfg = settings or load_settings()
    destination = interim_file(table, cfg)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if serialise:
        serialise_object_columns(frame, table)
    frame.to_parquet(destination, index=False)
    return destination


def load_all(
    settings: dict[str, Any] | None = None,
) -> dict[str, pd.DataFrame]:
    """Read every raw table, write its interim parquet, and return the frames."""
    cfg = settings or load_settings()
    frames: dict[str, pd.DataFrame] = {}
    serialisation: list[dict[str, Any]] = []
    for table in cfg["tables"]:
        frame = read_raw(table, cfg)
        serialisation.extend(serialise_object_columns(frame, table))
        destination = write_interim(table, frame, cfg, serialise=False)
        frames[table] = frame
        print(
            f"{table:<22} {frame.shape[0]:>7} x {frame.shape[1]:<3} -> "
            f"{destination.relative_to(PROJECT_ROOT)}"
        )
    _write_serialisation_audit(serialisation)
    for change in serialisation:
        print(
            f"  serialised {change['table']}.{change['column']}: "
            f"{change['datetime_values']} datetime cells -> ISO text"
        )
    return frames


def validate_shapes(
    frames: dict[str, pd.DataFrame], settings: dict[str, Any] | None = None
) -> None:
    """Assert the raw shapes declared in the settings (P0.08)."""
    cfg = settings or load_settings()
    expected = cfg["expected_raw_shapes"]
    problems: list[str] = []
    for table, (rows, cols) in expected.items():
        if table not in frames:
            problems.append(f"{table}: not loaded")
            continue
        actual = frames[table].shape
        if actual != (rows, cols):
            problems.append(f"{table}: expected {(rows, cols)}, got {actual}")
    if problems:
        raise AssertionError("Raw shape mismatch:\n" + "\n".join(problems))
    print(f"shapes OK: {len(expected)} tables match config/settings.yaml")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: ingest all raw files and assert their shapes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--settings",
        type=Path,
        default=None,
        help="alternative settings file (default: config/settings.yaml)",
    )
    args = parser.parse_args(argv)

    cfg = load_settings(args.settings)
    frames = load_all(cfg)
    validate_shapes(frames, cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
