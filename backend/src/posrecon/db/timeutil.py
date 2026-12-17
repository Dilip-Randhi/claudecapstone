"""Storage format for time values in SQLite (all TEXT).

Timestamps: UTC ISO-8601 with microseconds and a ``Z`` suffix, so lexicographic order equals time order and
range predicates (``published_at <= :as_of``) are exact. Dates: ``YYYY-MM-DD``. Values always originate from
``posrecon.clock.Clock`` (never from SQL ``now()``), which keeps scenarios and as-of queries deterministic.
"""

from __future__ import annotations

from datetime import UTC, date, datetime


def to_db_ts(value: datetime) -> str:
    """Format an aware datetime as UTC ISO-8601 ``YYYY-MM-DDTHH:MM:SS.ffffffZ``."""
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def from_db_ts(text: str) -> datetime:
    """Parse a stored timestamp back to an aware UTC datetime."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


def to_db_date(value: date) -> str:
    return value.isoformat()
