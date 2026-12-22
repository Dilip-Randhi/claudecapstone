"""P1: the generated dataset (eval.dataset.build_seed) injects every fault class through the real pipeline and keeps the rules."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def seeded(generated_db: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(f"file:{generated_db.as_posix()}?mode=ro", uri=True)
    yield conn
    conn.close()


def _open_reasons(conn: sqlite3.Connection) -> list[list[str]]:
    rows = conn.execute("SELECT reason_codes FROM recon_quarantine_case WHERE status = 'OPEN'")
    return [json.loads(r[0]) for r in rows]


def test_every_open_case_kind_exists(seeded: sqlite3.Connection) -> None:
    reasons = _open_reasons(seeded)
    assert sum("R08" in r for r in reasons) >= 2  # conflicting resends
    assert any("R01" in r for r in reasons)  # truncated day left open
    assert any({"R06", "R07"} & set(r) for r in reasons)  # cash mismatch


def test_cash_mismatch_day_is_quarantined_and_not_published(seeded: sqlite3.Connection) -> None:
    rows = seeded.execute(
        "SELECT q.store_id, q.business_date FROM recon_quarantine_case q WHERE q.status = 'OPEN' "
        "AND (q.reason_codes LIKE '%R06%' OR q.reason_codes LIKE '%R07%')"
    ).fetchall()
    assert rows
    for store, day in rows:
        state = seeded.execute(
            "SELECT status FROM recon_store_day_state WHERE store_id = ? AND business_date = ?",
            (store, day),
        ).fetchone()
        published = seeded.execute(
            "SELECT count(*) FROM publish_store_day_sales WHERE store_id = ? AND business_date = ? "
            "AND superseded_at IS NULL",
            (store, day),
        ).fetchone()[0]
        assert state[0] == "QUARANTINED"
        assert published == 0


def test_no_case_is_dated_after_now(seeded: sqlite3.Connection) -> None:
    """The seed window ends before today, so the API's real clock sees every case."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    latest = seeded.execute("SELECT max(opened_at) FROM recon_quarantine_case").fetchone()[0]
    assert latest is not None and latest[:19] <= now


def test_quarantined_day_with_a_version_is_flagged_under_review(seeded: sqlite3.Connection) -> None:
    """ADR-007: a quarantined day keeps its last published version but is flagged under_review."""
    bad = seeded.execute(
        "SELECT count(*) FROM recon_store_day_state s JOIN publish_store_day_sales p "
        "ON p.store_id = s.store_id AND p.business_date = s.business_date AND p.superseded_at IS NULL "
        "WHERE s.status = 'QUARANTINED' AND s.under_review = 0"
    ).fetchone()[0]
    assert bad == 0
