"""Generation profiles (plan section 8.3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Profile:
    """Size and window of a generated data set."""

    name: str
    stores: int
    days: int
    start_date: date


PROFILES: dict[str, Profile] = {
    "standard": Profile("standard", 12, 14, date(2026, 12, 1)),
    "eval": Profile("eval", 40, 90, date(2026, 9, 2)),
}
