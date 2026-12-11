"""The trash retention cutoff: the instant before which a deleted root has expired.

A pure module with no imports from the storage, so both the trash verbs that judge a destroy at
the trash head and the retention pass that purges beneath it read the one rule.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final

EARLIEST_UTC: Final = datetime.min.replace(tzinfo=UTC)
"""The earliest instant a cutoff or fence can name: ``datetime.min`` in UTC."""


def retention_cutoff(instant: datetime, trash_days: int) -> datetime:
    """UTC cutoff ``trash_days`` before *instant*, clamped to ``datetime.min`` UTC on overflow."""
    if trash_days < 0:
        raise ValueError(f"trash_days must be non-negative, got {trash_days}")
    utc = as_utc(instant)
    max_days = (utc - EARLIEST_UTC).days
    if trash_days > max_days:
        return EARLIEST_UTC
    return utc - timedelta(days=trash_days)


def as_utc(instant: datetime) -> datetime:
    """Normalize *instant* to UTC, clamping pre-year-1 positive-offset instants to ``datetime.min`` UTC."""
    if instant.tzinfo is None:
        return instant.replace(tzinfo=UTC)
    try:
        return instant.astimezone(UTC)
    except OverflowError:
        return EARLIEST_UTC
