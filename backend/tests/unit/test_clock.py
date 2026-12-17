from datetime import UTC, datetime, timedelta

import pytest

from posrecon.clock import IST, ManualClock, SystemClock


def test_manual_clock_is_deterministic_and_advances() -> None:
    start = datetime(2026, 12, 1, 23, 40, tzinfo=IST)
    clock = ManualClock(start)
    assert clock.now() == start
    clock.advance(timedelta(hours=1))
    assert clock.now() == start + timedelta(hours=1)
    clock.set(datetime(2026, 12, 3, 6, 0, tzinfo=IST))
    assert clock.now().date().isoformat() == "2026-12-03"


def test_manual_clock_rejects_naive_datetimes() -> None:
    with pytest.raises(ValueError):
        ManualClock(datetime(2026, 12, 1))  # noqa: DTZ001
    clock = ManualClock(datetime(2026, 12, 1, tzinfo=UTC))
    with pytest.raises(ValueError):
        clock.set(datetime(2026, 12, 2))  # noqa: DTZ001


def test_system_clock_is_timezone_aware() -> None:
    assert SystemClock().now().tzinfo is not None
