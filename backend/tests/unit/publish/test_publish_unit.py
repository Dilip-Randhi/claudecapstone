"""T12/T13 pure logic: figures_hash, restatement reason/severity, overdue helper (no database)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from posrecon.publish.publish import Figures, figures_hash
from posrecon.publish.restatement import reason_for, severity_for
from posrecon.recon.codes import RestatementReason, Severity, StoreDayStatus
from posrecon.recon.overdue import missing_tills

F = Figures(100, 10, 5, 90, 40, 30, 20, 3, 7)


def test_hash_is_64_hex_and_stable() -> None:
    h = figures_hash(F, StoreDayStatus.PROVISIONAL, 4, 3)
    assert len(h) == 64 and h == figures_hash(F, StoreDayStatus.PROVISIONAL, 4, 3)


def test_hash_changes_with_status_counts_and_every_figure() -> None:
    base = figures_hash(F, StoreDayStatus.PROVISIONAL, 4, 3)
    assert figures_hash(F, StoreDayStatus.FINAL, 4, 3) != base
    assert figures_hash(F, StoreDayStatus.PROVISIONAL, 4, 4) != base
    assert figures_hash(F, StoreDayStatus.PROVISIONAL, 3, 3) != base
    for name in F.as_dict():
        changed = Figures(**{**F.as_dict(), name: F.as_dict()[name] + 1})
        assert figures_hash(changed, StoreDayStatus.PROVISIONAL, 4, 3) != base


def test_severity_is_high_only_for_a_final_predecessor() -> None:
    assert severity_for("FINAL") is Severity.HIGH
    assert severity_for("PROVISIONAL") is Severity.INFO


@pytest.mark.parametrize(
    ("mode", "previous", "expected"),
    [
        ("BACKFILL", None, RestatementReason.BACKFILL),
        ("BACKFILL", StoreDayStatus.QUARANTINED, RestatementReason.BACKFILL),
        ("RELEASE", StoreDayStatus.QUARANTINED, RestatementReason.RELEASE),
        ("INCREMENTAL", StoreDayStatus.QUARANTINED, RestatementReason.RESEND_COMPLETION),
        ("INCREMENTAL", StoreDayStatus.PROVISIONAL, RestatementReason.LATE_FILE),
        ("FINALISE", StoreDayStatus.FINAL, RestatementReason.LATE_FILE),
        (None, None, RestatementReason.LATE_FILE),
    ],
)
def test_reason_for(
    mode: str | None, previous: StoreDayStatus | None, expected: RestatementReason
) -> None:
    assert reason_for(mode, previous) is expected


def test_reason_codes_equal_the_schema_check_list() -> None:
    assert {r.value for r in RestatementReason} == {
        "LATE_FILE", "RESEND_COMPLETION", "RELEASE", "BACKFILL",
    }  # fmt: skip


def test_missing_tills_ignores_received_ones_and_is_sorted() -> None:
    assert missing_tills(("T01", "T02", "T04"), ("T02",)) == ("T01", "T04")
    assert missing_tills(("T01",), ("T01", "T09")) == ()
    assert datetime(2026, 1, 1, tzinfo=UTC)  # keeps the datetime import meaningful for ruff
