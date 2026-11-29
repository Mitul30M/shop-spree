"""Logging, seeding and row-count helpers shared by every phase.

Implements PLAN.md P0.06:

* ``append_data_quality_entry`` — structured entry in ``outputs/logs/data_quality_log.md``
* ``append_progress_line``      — one line in ``outputs/logs/progress_log.md``
* ``check_row_count``           — assert and record before/after row counts
* ``set_seed``                  — seed Python and NumPy deterministically

The module never edits ``data/raw`` and never writes outside ``outputs/`` unless a
caller supplies an explicit path.
"""

from __future__ import annotations

import csv
import os
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "outputs" / "logs"
AUDIT_DIR = PROJECT_ROOT / "outputs" / "audit"

LOG_TZ = ZoneInfo("Asia/Kolkata")

DQ_KINDS = ("CORRECTION", "EXCLUSION", "ASSUMPTION", "DECISION", "DISCREPANCY")
DQKind = Literal["CORRECTION", "EXCLUSION", "ASSUMPTION", "DECISION", "DISCREPANCY"]


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------
def set_seed(seed: int = 42) -> None:
    """Seed Python and NumPy, and pin ``PYTHONHASHSEED`` for this process.

    Estimators are *not* seeded globally: every model, splitter, sampler and
    bootstrap must still receive ``random_state=seed`` explicitly (S9).
    """
    random.seed(seed)
    np.random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)


# ---------------------------------------------------------------------------
# Data-quality log
# ---------------------------------------------------------------------------
def append_data_quality_entry(
    *,
    dq_id: str,
    phase: int | str,
    table: str,
    kind: DQKind,
    what: str,
    rows_affected: str,
    why: str,
    impact: str,
    evidence: str,
    log_path: Path | str | None = None,
) -> None:
    """Append one entry to the data-quality log (format: AGENTS.md §11).

    Raises ``ValueError`` if the entry kind is unknown or ``dq_id`` already exists,
    so IDs can never be silently reused.
    """
    kind_upper = kind.upper()
    if kind_upper not in DQ_KINDS:
        raise ValueError(f"Unknown DQ kind {kind!r}; expected one of {DQ_KINDS}")

    path = Path(log_path) if log_path is not None else LOG_DIR / "data_quality_log.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""

    if re.search(rf"^### {re.escape(dq_id)} \|", existing, flags=re.MULTILINE):
        raise ValueError(f"{dq_id} already exists in {path}")

    block = (
        f"### {dq_id} | Phase {phase} | {table} | {kind_upper}\n"
        f"- What: {what}\n"
        f"- Rows affected: {rows_affected}\n"
        f"- Why: {why}\n"
        f"- Impact: {impact}\n"
        f"- Evidence: {evidence}\n"
    )

    with path.open("a", encoding="utf-8") as handle:
        if existing and not existing.endswith("\n"):
            handle.write("\n")
        handle.write("\n" + block)


# ---------------------------------------------------------------------------
# Progress log
# ---------------------------------------------------------------------------
def append_progress_line(
    *,
    phase_item: str,
    status: str,
    evidence: str,
    note: str = "",
    log_path: Path | str | None = None,
    when: datetime | None = None,
) -> None:
    """Append one progress line: ``YYYY-MM-DD HH:MM | P0.06 | done | evidence: …``."""
    moment = when or datetime.now(LOG_TZ)
    stamp = moment.astimezone(LOG_TZ).strftime("%Y-%m-%d %H:%M")

    line = f"{stamp} | {phase_item} | {status} | evidence: {evidence}"
    if note:
        line += f" | {note}"

    path = Path(log_path) if log_path is not None else LOG_DIR / "progress_log.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    with path.open("a", encoding="utf-8") as handle:
        if existing and not existing.endswith("\n"):
            handle.write("\n")
        handle.write(line + "\n")


# ---------------------------------------------------------------------------
# Numbers ledger
# ---------------------------------------------------------------------------
LEDGER_FIELDS = ("number_id", "value", "unit", "description", "source_file", "phase", "date")


def append_ledger_rows(
    rows: list[dict[str, object]],
    log_path: Path | str | None = None,
    when: datetime | None = None,
) -> list[str]:
    """Append rows to ``numbers_ledger.csv``, skipping descriptions already recorded.

    Returns the ids that were actually written. Idempotent by description, so re-running
    a notebook does not duplicate the ledger, and append-only, so existing rows are never
    rewritten (ADR-002).
    """
    path = Path(log_path) if log_path is not None else LOG_DIR / "numbers_ledger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)

    has_content = path.exists() and path.stat().st_size > 0
    existing_rows: list[dict[str, str]] = []
    if has_content:
        with path.open(newline="", encoding="utf-8") as handle:
            existing_rows = list(csv.DictReader(handle))

    seen_descriptions = {row.get("description", "") for row in existing_rows}
    numbers = [
        int(row["number_id"].split("-")[1])
        for row in existing_rows
        if row.get("number_id", "").startswith("N-") and row["number_id"].split("-")[1].isdigit()
    ]
    next_number = max(numbers, default=0) + 1

    stamp = (when or datetime.now(LOG_TZ)).astimezone(LOG_TZ).strftime("%Y-%m-%d")
    written: list[str] = []

    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LEDGER_FIELDS)
        if not has_content:
            writer.writeheader()
        for row in rows:
            description = str(row["description"])
            if description in seen_descriptions:
                continue
            payload = {
                "number_id": f"N-{next_number:04d}",
                "value": row["value"],
                "unit": row["unit"],
                "description": description,
                "source_file": row["source_file"],
                "phase": row["phase"],
                "date": row.get("date", stamp),
            }
            writer.writerow(payload)
            written.append(payload["number_id"])
            seen_descriptions.add(description)
            next_number += 1

    return written


# ---------------------------------------------------------------------------
# Row-count discipline (S1)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RowCountCheck:
    """Immutable record of a transformation's effect on row count."""

    step: str
    table: str
    rows_before: int
    rows_after: int
    expected_delta: int | None = None
    expected_rows_after: int | None = None
    evidence: str = ""

    @property
    def delta(self) -> int:
        """Net rows removed (negative) or added (positive)."""
        return self.rows_after - self.rows_before

    @property
    def status(self) -> str:
        """``PASS`` when both declared expectations hold, else ``FAIL``."""
        if self.expected_delta is not None and self.delta != self.expected_delta:
            return "FAIL"
        if (
            self.expected_rows_after is not None
            and self.rows_after != self.expected_rows_after
        ):
            return "FAIL"
        return "PASS"

    def validate(self) -> None:
        """Raise ``AssertionError`` if a declared expectation does not hold."""
        if self.expected_delta is not None and self.delta != self.expected_delta:
            raise AssertionError(
                f"{self.step}: expected delta {self.expected_delta}, got {self.delta} "
                f"({self.rows_before} -> {self.rows_after})"
            )
        if (
            self.expected_rows_after is not None
            and self.rows_after != self.expected_rows_after
        ):
            raise AssertionError(
                f"{self.step}: expected {self.expected_rows_after} rows, "
                f"got {self.rows_after}"
            )

    def as_dict(self) -> dict[str, object]:
        """Flatten the check for CSV output."""
        return {
            "step": self.step,
            "table": self.table,
            "rows_before": self.rows_before,
            "rows_after": self.rows_after,
            "delta": self.delta,
            "expected_delta": "" if self.expected_delta is None else self.expected_delta,
            "expected_rows_after": (
                "" if self.expected_rows_after is None else self.expected_rows_after
            ),
            "status": self.status,
            "evidence": self.evidence,
        }


ROW_COUNT_FIELDS = [
    "step",
    "table",
    "rows_before",
    "rows_after",
    "delta",
    "expected_delta",
    "expected_rows_after",
    "status",
    "evidence",
]


def check_row_count(
    *,
    step: str,
    table: str,
    rows_before: int,
    rows_after: int,
    expected_delta: int | None = None,
    expected_rows_after: int | None = None,
    evidence: str = "",
    record_path: Path | str | None = None,
) -> RowCountCheck:
    """Record a before/after row count, assert any declared expectation, return it.

    The row is written to ``outputs/audit/row_counts.csv`` *before* the assertion
    fires, so a failed transformation is still auditable.
    """
    check = RowCountCheck(
        step=step,
        table=table,
        rows_before=int(rows_before),
        rows_after=int(rows_after),
        expected_delta=expected_delta,
        expected_rows_after=expected_rows_after,
        evidence=evidence,
    )

    path = Path(record_path) if record_path is not None else AUDIT_DIR / "row_counts.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ROW_COUNT_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(check.as_dict())

    check.validate()
    return check
