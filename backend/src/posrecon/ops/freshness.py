"""FRESHNESS_BREACH (design 11.3, T14): store-days with a file by 02:00 that are not published by 06:00.

For business date D the deadlines are D+1 02:00 IST (file received) and D+1 06:00 IST (published). A store-day
breaches when its first file arrived by the first deadline, the second deadline has passed, and it has no published
version (or its first version was published after the deadline). One alert per store-day (dedupe key).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import Engine, text

from posrecon.clock import IST, Clock
from posrecon.db.timeutil import to_db_ts
from posrecon.ops import alerts

FILES_BY = time(2, 0)
PUBLISHED_BY = time(6, 0)


def _deadline(business_date: str, at: time) -> datetime:
    return datetime.combine(date.fromisoformat(business_date) + timedelta(days=1), at, tzinfo=IST)


def freshness_breaches(engine: Engine, clock: Clock) -> list[tuple[str, str]]:
    """(store_id, business_date) pairs in breach right now."""
    now = clock.now()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT store_id, business_date, first_file_at, first_published_at FROM ops_v_store_day_freshness"
            )
        ).all()
    out: list[tuple[str, str]] = []
    for store, day, first_file, first_pub in rows:
        files_by, published_by = _deadline(day, FILES_BY), _deadline(day, PUBLISHED_BY)
        if now < published_by or str(first_file) > to_db_ts(files_by):
            continue
        if first_pub is None or str(first_pub) > to_db_ts(published_by):
            out.append((str(store), str(day)))
    return out


def raise_freshness_alerts(engine: Engine, clock: Clock) -> int:
    """Record one FRESHNESS_BREACH alert per breaching store-day (idempotent). Returns the new alerts."""
    new = [
        alerts.freshness_breach(store, day, _deadline(day, PUBLISHED_BY).isoformat())
        for store, day in freshness_breaches(engine, clock)
    ]
    return alerts.record_alerts(engine, clock, new) if new else 0


def freshness_summary(engine: Engine, clock: Clock, business_date: str) -> dict[str, object]:
    """Metrics block for one business date: store-days with a file by 02:00, published by 06:00, breaches."""
    files_by, published_by = (
        _deadline(business_date, FILES_BY),
        _deadline(business_date, PUBLISHED_BY),
    )
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT first_file_at, first_published_at FROM ops_v_store_day_freshness WHERE business_date = :d"
            ),
            {"d": business_date},
        ).all()
        last = conn.execute(
            text("SELECT max(finished_at) FROM ops_pipeline_run WHERE status = 'SUCCEEDED'")
        ).scalar()
    early = [r for r in rows if str(r[0]) <= to_db_ts(files_by)]
    on_time = [r for r in early if r[1] is not None and str(r[1]) <= to_db_ts(published_by)]
    breaches = (
        len(early) - len(on_time) if clock.now() >= published_by else 0
    )  # undecided until the deadline passes
    return {
        "deadline_local": "06:00",
        "store_days_with_files_by_0200": len(early),
        "published_by_0600": len(on_time),
        "breaches": breaches,
        "last_run_finished_at": last,
    }
