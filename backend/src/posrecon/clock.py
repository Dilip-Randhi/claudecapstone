"""Injectable clock. ALL application time comes from here (CLAUDE.md non-negotiable).

Never call ``datetime.now()``, ``utcnow()``, ``date.today()`` or ``time.time()`` anywhere else in
``src/``; ruff (TID251) and ``scripts/check_boundaries.py`` enforce this. Tests and scenarios use
``ManualClock`` so finalisation, overdue and as-of behaviour are deterministic.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class Clock(Protocol):
    """Source of the current instant. Always timezone-aware."""

    def now(self) -> datetime: ...


class SystemClock:
    """Real wall clock. Only the composition root (CLI / orchestration) should construct this."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class ManualClock:
    """Deterministic clock for tests, scenarios and chaos runs (simulated time)."""

    def __init__(self, start: datetime) -> None:
        if start.tzinfo is None:
            raise ValueError("ManualClock requires a timezone-aware datetime")
        self._now = start

    def now(self) -> datetime:
        return self._now

    def set(self, instant: datetime) -> None:
        if instant.tzinfo is None:
            raise ValueError("ManualClock requires a timezone-aware datetime")
        self._now = instant

    def advance(self, delta: timedelta) -> None:
        self._now = self._now + delta
