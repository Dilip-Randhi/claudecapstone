"""Parameterised queries replacing PostgreSQL functions from plan Appendix A (SQLite views take no parameters).

* ``ref.expected_tills(store, date)``     -> ``expected_tills``  (semantics identical to Appendix A)
* ``publish.store_day_as_of(timestamptz)`` -> ``store_day_as_of`` (as-of reporting, FR17)
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Connection, text

from posrecon.db.timeutil import to_db_date, to_db_ts

EXPECTED_TILLS_SQL = text(
    """
    SELECT t.till_id
    FROM ref_till t
    WHERE t.store_id = :store
      AND t.active_from <= :d
      AND (t.active_to IS NULL OR t.active_to >= :d)
      AND NOT EXISTS (SELECT 1 FROM ref_store_closure c
                      WHERE c.store_id = :store AND c.business_date = :d)
      AND NOT EXISTS (SELECT 1 FROM ref_till_closure c
                      WHERE c.store_id = :store AND c.till_id = t.till_id
                        AND c.business_date = :d)
    ORDER BY t.till_id
    """
)

STORE_DAY_AS_OF_SQL = text(
    """
    SELECT * FROM publish_store_day_sales
    WHERE published_at <= :as_of
      AND (superseded_at IS NULL OR superseded_at > :as_of)
    ORDER BY store_id, business_date
    """
)


def expected_tills(conn: Connection, store_id: str, business_date: date) -> list[str]:
    """Tills expected to send a file for the store-day (the definition of 'complete')."""
    rows = conn.execute(EXPECTED_TILLS_SQL, {"store": store_id, "d": to_db_date(business_date)})
    return [str(r[0]) for r in rows]


def store_day_as_of(conn: Connection, as_of: datetime) -> list[dict[str, object]]:
    """Figures that were current at ``as_of``: 'what did the report say at 9 AM on Tuesday?'."""
    rows = conn.execute(STORE_DAY_AS_OF_SQL, {"as_of": to_db_ts(as_of)})
    return [dict(r._mapping) for r in rows]
