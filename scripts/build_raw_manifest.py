#!/usr/bin/env python3
"""Build the immutable raw-file manifest (PLAN.md P0.03).

Reads every data file in ``data/raw/`` (never writes there), and records its
size, SHA-256, detected format, sheet and shape in
``outputs/audit/raw_file_manifest.csv``.

Usage::

    python scripts/build_raw_manifest.py
    python scripts/build_raw_manifest.py --check   # fail if any hash changed
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import zipfile
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT = ROOT / "outputs" / "audit" / "raw_file_manifest.csv"

FIELDS = [
    "file_name",
    "relative_path",
    "size_bytes",
    "sha256",
    "detected_format",
    "sheet_name",
    "rows",
    "columns",
]

CHUNK = 1 << 20  # 1 MiB


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 digest of ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def detect_format(path: Path) -> str:
    """Detect the container format from magic bytes, not the extension."""
    with path.open("rb") as handle:
        magic = handle.read(8)

    if magic.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as archive:
                if "xl/workbook.xml" in archive.namelist():
                    return "xlsx"
        except zipfile.BadZipFile:
            pass
        return "zip"
    if magic.startswith(b"%PDF"):
        return "pdf"
    if path.suffix.lower() == ".csv":
        return "csv"
    return "unknown"


def workbook_shape(path: Path, fmt: str) -> tuple[str, int, int]:
    """Return (first_sheet_name, data_rows, columns) for an xlsx file.

    ``max_row`` counts the header, so one is subtracted to keep ``rows``
    comparable with the shape assertions in P0.08 and the case brief.
    """
    if fmt != "xlsx":
        return "", 0, 0
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[workbook.sheetnames[0]]
        return sheet.title, max((sheet.max_row or 1) - 1, 0), sheet.max_column or 0
    finally:
        workbook.close()


def build_rows() -> list[dict[str, object]]:
    """Profile every raw data file in a deterministic order."""
    files = sorted(
        p for p in RAW_DIR.iterdir() if p.is_file() and not p.name.startswith(".")
    )
    if not files:
        raise FileNotFoundError(f"No raw data files found in {RAW_DIR}")

    rows: list[dict[str, object]] = []
    for path in files:
        fmt = detect_format(path)
        sheet, n_rows, n_cols = workbook_shape(path, fmt)
        rows.append(
            {
                "file_name": path.name,
                "relative_path": str(path.relative_to(ROOT)),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "detected_format": fmt,
                "sheet_name": sheet,
                "rows": n_rows,
                "columns": n_cols,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the existing manifest instead of writing it",
    )
    args = parser.parse_args()

    rows = build_rows()

    if args.check:
        if not OUT.exists():
            print(f"ERROR: manifest missing: {OUT}", file=sys.stderr)
            return 2
        with OUT.open(newline="", encoding="utf-8") as handle:
            recorded = {r["file_name"]: r for r in csv.DictReader(handle)}
        problems = [
            r["file_name"]
            for r in rows
            if r["file_name"] not in recorded
            or recorded[r["file_name"]]["sha256"] != r["sha256"]
        ]
        if problems:
            print(f"ERROR: hash mismatch for: {', '.join(problems)}", file=sys.stderr)
            return 1
        print(f"OK: {len(rows)} raw files match the recorded SHA-256 hashes")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    for row in rows:
        print(
            f"{row['file_name']:<55} {row['detected_format']:<5} "
            f"{row['rows']:>7} x {row['columns']:<3} {row['sha256'][:12]}…"
        )
    print(f"\nwrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
