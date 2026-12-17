"""T11: state machine decision, legal transitions, finalise_after (OD-4: D+2 06:00 IST)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest

from posrecon.recon.codes import StoreDayStatus as S
from posrecon.recon.state import (
    LEGAL,
    IllegalTransitionError,
    decide_status,
    finalise_after,
    transition_path,
)


def decide(**kw: object) -> S:
    base: dict[str, object] = {
        "received": 1,
        "any_failed": False,
        "all_expected_reconciled": False,
        "past_finalise_after": False,
        "previous": None,
    }
    return decide_status(**{**base, **kw})  # type: ignore[arg-type]


def test_finalise_after_is_d_plus_2_0600_ist() -> None:
    fa = finalise_after(date(2026, 12, 1), 2, time(6, 0))
    assert fa.astimezone(UTC) == datetime(2026, 12, 3, 0, 30, tzinfo=UTC)


def test_decisions() -> None:
    assert decide(received=0) is S.AWAITING
    assert decide(any_failed=True) is S.QUARANTINED
    assert decide() is S.PROVISIONAL
    assert decide(all_expected_reconciled=True) is S.PROVISIONAL  # before finalise_after
    assert decide(past_finalise_after=True) is S.PROVISIONAL  # tills missing: never FINAL
    assert decide(all_expected_reconciled=True, past_finalise_after=True) is S.FINAL
    assert (
        decide(any_failed=True, all_expected_reconciled=True, past_finalise_after=True)
        is S.QUARANTINED
    )


def test_clean_final_day_is_never_downgraded() -> None:
    assert decide(previous=S.FINAL) is S.FINAL


def test_transition_paths() -> None:
    assert transition_path(S.PROVISIONAL, S.PROVISIONAL) == []
    assert transition_path(None, S.PROVISIONAL) == [S.PROVISIONAL]
    assert transition_path(S.AWAITING, S.FINAL) == [S.PROVISIONAL, S.FINAL]
    assert transition_path(None, S.FINAL) == [S.PROVISIONAL, S.FINAL]
    assert transition_path(S.FINAL, S.QUARANTINED) == [S.QUARANTINED]
    assert transition_path(S.QUARANTINED, S.FINAL) == [S.FINAL]


@pytest.mark.parametrize(
    ("prev", "new"),
    [
        (S.FINAL, S.PROVISIONAL),
        (S.PROVISIONAL, S.AWAITING),
        (S.QUARANTINED, S.AWAITING),
        (S.FINAL, S.AWAITING),
    ],
)
def test_illegal_transitions_raise(prev: S, new: S) -> None:
    with pytest.raises(IllegalTransitionError):
        transition_path(prev, new)


def test_legal_set_matches_figure_6() -> None:
    assert (S.AWAITING, S.FINAL) not in LEGAL and (S.FINAL, S.PROVISIONAL) not in LEGAL
    assert len(LEGAL) == 10
