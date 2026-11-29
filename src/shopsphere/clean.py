"""Cleaning and the relational model (PLAN.md Phase 2).

Rules that every function here obeys:

* ``data/raw`` and ``data/interim`` are never modified; functions return new frames.
* Category normalisation is an **explicit lookup**, never a guess. An unmapped value
  raises rather than passing through.
* A dedupe keeps the latest row by its declared timestamp and **proves** that the rows
  being collapsed differed only in that timestamp.
* Missing values are preserved as missing. Nothing is zero-filled or imputed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from shopsphere.timeutils import parse_utc

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAPPING_DIR = PROJECT_ROOT / "config" / "mappings"

#: Logical name -> file in ``config/mappings/``.
MAPPING_FILES: dict[str, str] = {
    "gender": "gender_map.csv",
    "region": "region_map.csv",
}

MAPPING_COLUMNS = ("raw_value", "canonical")


# ---------------------------------------------------------------------------
# P2.01 — explicit mappings
# ---------------------------------------------------------------------------
def load_mapping(name: str, mapping_dir: Path | str | None = None) -> dict[str, str]:
    """Load a mapping file as ``{raw_value: canonical}``.

    Raises if the file is missing, malformed, or maps the same raw value twice — a
    silently overwritten mapping entry would make cleaning non-reproducible.
    """
    filename = MAPPING_FILES.get(name, name)
    path = Path(mapping_dir or MAPPING_DIR) / filename
    if not path.exists():
        raise FileNotFoundError(f"Mapping file missing: {path}")

    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if tuple(frame.columns) != MAPPING_COLUMNS:
        raise ValueError(f"{path}: expected columns {MAPPING_COLUMNS}, got {tuple(frame.columns)}")
    if frame["raw_value"].duplicated().any():
        dupes = sorted(frame.loc[frame["raw_value"].duplicated(), "raw_value"].unique())
        raise ValueError(f"{path}: duplicate raw_value entries: {dupes}")
    if (frame["canonical"].str.strip() == "").any():
        raise ValueError(f"{path}: empty canonical value")

    return dict(zip(frame["raw_value"], frame["canonical"]))


def mapping_report(
    series: pd.Series, mapping: Mapping[str, str], *, table: str, column: str
) -> dict[str, Any]:
    """Describe how a mapping applies to one column, without changing anything."""
    observed = series.dropna().astype(str)
    unmapped = sorted(set(observed.unique()) - set(mapping))
    mapped = series.map(dict(mapping))

    not_null = series.notna()
    changed = int((mapped[not_null] != series[not_null]).sum())

    return {
        "table": table,
        "column": column,
        "rows": len(series),
        "raw_distinct": int(observed.nunique()),
        "canonical_distinct": int(mapped.dropna().nunique()),
        "unmapped_distinct": len(unmapped),
        "unmapped_values": " | ".join(unmapped),
        "nulls_preserved": int(series.isna().sum()),
        "rows_relabelled": changed,
        "status": "PASS" if not unmapped else "FAIL",
    }


def apply_mapping(series: pd.Series, mapping: Mapping[str, str], *, column: str) -> pd.Series:
    """Map raw labels to canonical ones, raising on any unmapped value."""
    mapped = series.map(dict(mapping))
    unmapped = series.notna() & mapped.isna()
    if unmapped.any():
        values = sorted(series[unmapped].astype(str).unique().tolist())
        raise ValueError(
            f"{column}: {int(unmapped.sum())} rows have values with no mapping: {values}"
        )
    return mapped


def mapping_application_report(
    frames: Mapping[str, pd.DataFrame],
    gender_map: Mapping[str, str],
    region_map: Mapping[str, str],
) -> pd.DataFrame:
    """Coverage report for every column the mappings touch."""
    return pd.DataFrame(
        [
            mapping_report(
                frames["customer"]["gender"], gender_map, table="customer", column="gender"
            ),
            mapping_report(
                frames["customer"]["region"], region_map, table="customer", column="region"
            ),
            mapping_report(
                frames["channel_region_daily"]["region"],
                region_map,
                table="channel_region_daily",
                column="region",
            ),
        ]
    )


# ---------------------------------------------------------------------------
# Dedupe primitives
# ---------------------------------------------------------------------------
def keep_latest(
    frame: pd.DataFrame, keys: Sequence[str], timestamp_column: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a frame into the latest row per key and the superseded rows.

    "Latest" is the maximum ``timestamp_column`` within the key. Returns
    ``(kept, dropped)`` with fresh, contiguous indexes.
    """
    keys = list(keys)
    timestamps = parse_utc(frame[timestamp_column])
    if timestamps.isna().any():
        raise ValueError(f"{timestamp_column} contains unparseable timestamps")

    ordered = frame.assign(_dedupe_ts=timestamps).sort_values(
        ["_dedupe_ts", *keys], kind="mergesort"
    )
    keep_mask = ~ordered.duplicated(subset=keys, keep="last")

    kept = ordered.loc[keep_mask].drop(columns="_dedupe_ts").reset_index(drop=True)
    dropped = ordered.loc[~keep_mask].drop(columns="_dedupe_ts").reset_index(drop=True)
    return kept, dropped


def differing_columns_within_groups(
    frame: pd.DataFrame, keys: Sequence[str], *, ignore: Iterable[str] = ()
) -> dict[str, int]:
    """Return ``{column: number_of_groups_that_differ}`` for duplicated key groups.

    ``ignore`` names the column(s) allowed to differ — normally the lineage
    timestamp that decides which row survives.
    """
    keys = list(keys)
    ignored = set(ignore)
    duplicated = frame[frame.duplicated(subset=keys, keep=False)]
    if duplicated.empty:
        return {}

    grouped = duplicated.groupby(keys, dropna=False)
    differences: dict[str, int] = {}
    for column in frame.columns:
        if column in ignored:
            continue
        counts = grouped[column].nunique(dropna=False)
        differing = int((counts > 1).sum())
        if differing:
            differences[column] = differing
    return differences


def assert_identical_except(
    frame: pd.DataFrame, keys: Sequence[str], *, ignore: Iterable[str], table: str
) -> None:
    """Raise unless duplicated key groups are identical once ``ignore`` is excluded."""
    differences = differing_columns_within_groups(frame, keys, ignore=ignore)
    if differences:
        detail = ", ".join(f"{column} ({n} groups)" for column, n in differences.items())
        raise ValueError(
            f"{table}: duplicate keys differ in columns other than {sorted(ignore)}: {detail}"
        )


# ---------------------------------------------------------------------------
# P2.02 / P2.03 / P2.04 — the three dedupes
# ---------------------------------------------------------------------------
def normalise_customer(
    frame: pd.DataFrame, gender_map: Mapping[str, str], region_map: Mapping[str, str]
) -> pd.DataFrame:
    """Add canonical ``gender`` / ``region`` beside the retained raw labels."""
    out = frame.rename(columns={"gender": "gender_raw", "region": "region_raw"})
    out["gender"] = apply_mapping(out["gender_raw"], gender_map, column="customer.gender")
    out["region"] = apply_mapping(out["region_raw"], region_map, column="customer.region")
    return out


def dedupe_customer(
    frame: pd.DataFrame, gender_map: Mapping[str, str], region_map: Mapping[str, str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.02 — one row per customer (latest snapshot) plus the superseded snapshots."""
    latest, superseded = keep_latest(frame, ["customer_id"], "record_updated_ts_utc")
    dim = normalise_customer(latest, gender_map, region_map)
    history = normalise_customer(superseded, gender_map, region_map)
    return dim, history


def dedupe_touchpoint(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.03 — drop duplicated ``touchpoint_id`` after proving the rows are identical."""
    assert_identical_except(
        frame, ["touchpoint_id"], ignore=["ingestion_ts_utc"], table="touchpoint"
    )
    return keep_latest(frame, ["touchpoint_id"], "ingestion_ts_utc")


def dedupe_campaign_day(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """P2.04 — drop duplicated campaign-days after proving the metrics are identical."""
    assert_identical_except(
        frame,
        ["performance_date", "campaign_id"],
        ignore=["record_loaded_ts_utc"],
        table="campaign_daily",
    )
    return keep_latest(frame, ["performance_date", "campaign_id"], "record_loaded_ts_utc")


# ---------------------------------------------------------------------------
# Evidence tables
# ---------------------------------------------------------------------------
def duplicate_proof(frames: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Prove, per key, which columns differ inside duplicate groups."""
    specs = [
        ("customer", ["customer_id"], "record_updated_ts_utc"),
        ("touchpoint", ["touchpoint_id"], "ingestion_ts_utc"),
        ("campaign_daily", ["performance_date", "campaign_id"], "record_loaded_ts_utc"),
    ]

    rows: list[dict[str, Any]] = []
    for table, keys, timestamp_column in specs:
        frame = frames[table]
        duplicated = frame[frame.duplicated(subset=keys, keep=False)]
        differences = differing_columns_within_groups(frame, keys, ignore=[timestamp_column])
        rows.append(
            {
                "table": table,
                "key_columns": " + ".join(keys),
                "lineage_column": timestamp_column,
                "rows_in_duplicate_groups": len(duplicated),
                "duplicate_keys": int(duplicated.groupby(keys, dropna=False).ngroups),
                "columns_compared": len(frame.columns) - 1,
                "columns_differing": ", ".join(sorted(differences)) or "none",
                "n_differing_columns": len(differences),
                "identical_except_lineage": "Y" if not differences else "N",
            }
        )
    return pd.DataFrame(rows)


def dedupe_counts(
    customer_in: int, customer_dim: int, customer_history: int,
    touchpoint_in: int, touchpoint_out: int,
    campaign_in: int, campaign_out: int,
) -> pd.DataFrame:
    """Row accounting for the three dedupes (feeds the P2.14 reconciliation)."""
    return pd.DataFrame(
        [
            {"table": "customer_dim", "rows_in": customer_in, "rows_out": customer_dim,
             "rows_removed": customer_in - customer_dim, "reason": "latest snapshot per customer"},
            {"table": "customer_history", "rows_in": 0, "rows_out": customer_history,
             "rows_removed": 0, "reason": "superseded snapshots retained"},
            {"table": "touchpoint", "rows_in": touchpoint_in, "rows_out": touchpoint_out,
             "rows_removed": touchpoint_in - touchpoint_out, "reason": "latest ingestion per touchpoint_id"},
            {"table": "campaign_day", "rows_in": campaign_in, "rows_out": campaign_out,
             "rows_removed": campaign_in - campaign_out, "reason": "latest load per campaign-day"},
        ]
    )


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def build_clean_tables(
    frames: Mapping[str, pd.DataFrame],
    settings: Mapping[str, Any] | None = None,
    out_dir: Path | str | None = None,
    audit_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Build and save the Phase 2 tables for P2.01–P2.04.

    Only the four tables in scope for this batch are written: ``customer_dim``,
    ``customer_history``, ``touchpoint`` and ``campaign_day``. Later items extend this.
    """
    if settings is None:
        from shopsphere.io import load_settings

        settings = load_settings()

    destination = Path(out_dir) if out_dir is not None else PROJECT_ROOT / settings["paths"]["clean"]
    evidence = Path(audit_dir) if audit_dir is not None else PROJECT_ROOT / settings["paths"]["audit"]
    destination.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)

    gender_map = load_mapping("gender")
    region_map = load_mapping("region")

    mappings = mapping_application_report(frames, gender_map, region_map)
    proof = duplicate_proof(frames)

    customer_dim, customer_history = dedupe_customer(
        frames["customer"], gender_map, region_map
    )
    touchpoint, touchpoint_dropped = dedupe_touchpoint(frames["touchpoint"])
    campaign_day, campaign_dropped = dedupe_campaign_day(frames["campaign_daily"])

    counts = dedupe_counts(
        customer_in=len(frames["customer"]),
        customer_dim=len(customer_dim),
        customer_history=len(customer_history),
        touchpoint_in=len(frames["touchpoint"]),
        touchpoint_out=len(touchpoint),
        campaign_in=len(frames["campaign_daily"]),
        campaign_out=len(campaign_day),
    )

    written: dict[str, Path] = {}
    for name, frame in [
        ("customer_dim", customer_dim),
        ("customer_history", customer_history),
        ("touchpoint", touchpoint),
        ("campaign_day", campaign_day),
    ]:
        path = destination / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        written[name] = path

    mappings.to_csv(evidence / "mapping_application.csv", index=False)
    proof.to_csv(evidence / "duplicate_proof.csv", index=False)
    counts.to_csv(evidence / "dedupe_counts.csv", index=False)

    return {
        "customer_dim": customer_dim,
        "customer_history": customer_history,
        "touchpoint": touchpoint,
        "campaign_day": campaign_day,
        "touchpoint_dropped": touchpoint_dropped,
        "campaign_dropped": campaign_dropped,
        "mappings": mappings,
        "proof": proof,
        "counts": counts,
        "gender_map": gender_map,
        "region_map": region_map,
        "written": written,
        "out_dir": destination,
        "audit_dir": evidence,
    }
