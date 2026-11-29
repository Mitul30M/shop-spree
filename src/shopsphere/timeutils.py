"""Timestamp parsing rules shared by every phase.

Established in PLAN.md P1.05 and recorded in ``DQ-002`` / ``DQ-006``.

``event_timestamp`` arrives in three shapes, and each needs a different rule:

===============  ========  ==========================================
shape            rows      rule
===============  ========  ==========================================
``…Z``           335,571   already UTC
``…+05:30``      29,961    explicit IST offset
no offset        7,428     IST wall-clock with the offset lost
===============  ========  ==========================================

The third group is the only judgement call. Reading them as UTC reconciles with
``event_date_reported`` on 76.05% of those rows; reading them as IST wall-clock
reconciles on 99.64%, matching the 99.59% baseline of the rows whose offset *is*
known. They are therefore IST, not UTC, and treating them as UTC shifts 7,428
events by 5.5 hours — enough to move 4 events outside the declared data period.

Nothing here decides the *business-date* convention used for reporting. That was
settled in PLAN.md P2.06 (`DQ-014`): an event's business date is its **UTC**
calendar date, because that is the basis on which purchases reconcile exactly to
`channel_region_daily.total_orders`. ``SOURCE_LOCAL_TZ`` is only the clock the
offset-less values were written in; it is not the business date.
"""

from __future__ import annotations

import pandas as pd

SOURCE_LOCAL_TZ = "Asia/Kolkata"

FORMAT_UTC = "ISO-8601 UTC (Z)"
FORMAT_IST = "ISO-8601 IST (+05:30)"
FORMAT_NAIVE = "naive IST wall-clock (no offset)"
FORMAT_MISSING = "missing"


def classify_event_timestamp_format(series: pd.Series) -> pd.Series:
    """Label each ``event_timestamp`` value by the shape it arrived in."""
    text = series.astype("string")
    labels = pd.Series("", index=series.index, dtype="string")

    is_utc = text.str.endswith("Z").fillna(False)
    is_ist = text.str.endswith("+05:30").fillna(False)

    labels[is_utc] = FORMAT_UTC
    labels[is_ist] = FORMAT_IST
    labels[~(is_utc | is_ist) & series.notna()] = FORMAT_NAIVE
    labels[series.isna()] = FORMAT_MISSING
    return labels


def parse_event_timestamp(series: pd.Series) -> pd.Series:
    """Parse ``event_timestamp`` to UTC-aware datetimes.

    Explicit offsets are honoured as given; values with no offset are read as
    ``Asia/Kolkata`` wall-clock time and converted to UTC. Unparseable values
    become ``NaT`` rather than raising, so a caller can count them.
    """
    text = series.astype("string")

    is_utc = text.str.endswith("Z").fillna(False)
    is_ist = text.str.endswith("+05:30").fillna(False)
    is_naive = ~(is_utc | is_ist) & series.notna()

    parts: list[pd.Series] = []
    if is_utc.any():
        parts.append(pd.to_datetime(series[is_utc], utc=True, format="mixed"))
    if is_ist.any():
        parts.append(pd.to_datetime(series[is_ist], utc=True, format="mixed"))
    if is_naive.any():
        parts.append(
            pd.to_datetime(series[is_naive], format="mixed", errors="coerce")
            .dt.tz_localize(SOURCE_LOCAL_TZ, ambiguous="NaT", nonexistent="NaT")
            .dt.tz_convert("UTC")
        )

    if not parts:
        return pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns, UTC]")
    return pd.concat(parts).reindex(series.index)


def parse_utc(series: pd.Series) -> pd.Series:
    """Parse a ``*_ts_utc`` text column to UTC-aware datetimes.

    These columns are documented as ISO-8601 UTC and in the raw data always end
    in ``Z``, so no localisation rule is needed.
    """
    return pd.to_datetime(series, utc=True, format="mixed", errors="coerce")
