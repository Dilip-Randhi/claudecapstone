"""T17 alerts on a real SQLite file: raise once per dedupe key, W01, rollback with the transaction."""

from __future__ import annotations

from sqlalchemy import text

from posrecon.clock import ManualClock
from posrecon.db.engine import transaction
from posrecon.ops import alerts
from tests.integration.conftest import NOW, Db

CLOCK = ManualClock(NOW)


def _count(db: Db) -> int:
    with db.readonly.connect() as c:
        return int(c.execute(text("SELECT count(*) FROM ops_alert")).scalar_one())


def test_alert_raised_once_per_dedupe_key(db: Db) -> None:
    a = alerts.till_overdue("S012", "2026-12-01", ("T03",))
    sink = alerts.AlertSink()
    with transaction(db.pipeline) as conn:
        assert alerts.raise_alert(conn, CLOCK, a, sink) is True
        assert alerts.raise_alert(conn, CLOCK, a, sink) is False
    assert _count(db) == 1 and len(sink.pending) == 1


def test_alert_rolls_back_with_its_transaction(db: Db) -> None:
    try:
        with transaction(db.pipeline) as conn:
            alerts.raise_alert(conn, CLOCK, alerts.till_overdue("S012", "2026-12-01", ("T03",)))
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert _count(db) == 0


def _publish(conn, date: str, net: int, txns: int, v: int = 1) -> None:  # type: ignore[no-untyped-def]
    conn.execute(
        text(
            "INSERT INTO publish_store_day_sales (store_id, business_date, version, status, sales_paise, "
            "returns_paise, discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, txn_count, "
            "line_count, tills_expected, tills_reported, figures_hash, published_run_id, published_at) "
            "VALUES ('S012', :d, :v, 'PROVISIONAL', :n, 0, 0, :n, :n, 0, 0, :t, 1, 1, 1, :h, 1, :ts)"
        ),
        {"d": date, "v": v, "n": net, "t": txns, "h": "c" * 64, "ts": "2026-12-01T00:00:00Z"},
    )


def test_w01_volume_anomaly_against_same_weekday_median(db: Db) -> None:
    # 2026-12-15 is a Tuesday; the previous four Tuesdays are 12-08, 12-01, 11-24, 11-17.
    with transaction(db.pipeline) as conn:
        for d in ("2026-12-08", "2026-12-01", "2026-11-24"):
            _publish(conn, d, 1_000_000, 100)
        _publish(conn, "2026-12-15", 1_000_000, 100)
        assert alerts.check_volume(conn, "S012", "2026-12-15") is None  # normal
        _publish(
            conn, "2026-12-22", 400_000, 100
        )  # a Tuesday, net -60% vs the 12-15/12-08/12-01 median
        a = alerts.check_volume(conn, "S012", "2026-12-22")
    assert a is not None and a.code is alerts.AlertCode.VOLUME_ANOMALY
    assert a.payload["metric"] == "net_sales_paise" and a.severity is alerts.AlertSeverity.INFO


def test_w01_needs_a_baseline(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        _publish(conn, "2026-12-08", 1_000_000, 100)
        _publish(conn, "2026-12-15", 1, 1)
        assert alerts.check_volume(conn, "S012", "2026-12-15") is None


def test_run_failed_and_invariant_alerts_are_recorded_once(db: Db) -> None:
    from posrecon.ops import runs

    run_id = runs.start_run(db.pipeline, CLOCK, mode="INCREMENTAL", code_version="t")
    runs.fail_run(db.pipeline, CLOCK, run_id, "boom")
    runs.fail_run(db.pipeline, CLOCK, run_id, "boom again")  # same run: deduped
    inv = [alerts.invariant_broken("I2", "S012", "2026-12-01", "x")] * 2
    assert alerts.record_alerts(db.pipeline, CLOCK, inv) == 1
    with db.readonly.connect() as c:
        rows = c.execute(text("SELECT code, severity FROM ops_alert ORDER BY code")).all()
    assert [tuple(r) for r in rows] == [("INVARIANT_BROKEN", "HIGH"), ("RUN_FAILED", "HIGH")]


def _file(conn, sha: str, received: str, day: str) -> None:  # type: ignore[no-untyped-def]
    conn.execute(
        text(
            "INSERT INTO landing_source_file (sha256, original_name, stored_path, size_bytes, first_received_at, "
            "store_id, till_id, business_date) VALUES (:h, 'f', 'p', 1, :r, 'S012', 'T01', :d)"
        ),
        {"h": sha * 64, "r": received, "d": day},
    )


def test_freshness_breach_raised_once_only_after_the_06_00_deadline(db: Db) -> None:
    from datetime import datetime

    from posrecon.clock import IST
    from posrecon.ops.freshness import freshness_breaches, raise_freshness_alerts

    with transaction(db.pipeline) as conn:
        _file(conn, "a", "2026-12-01T20:00:00Z", "2026-12-01")  # 01:30 IST on 12-02: by 02:00
        _file(
            conn, "b", "2026-12-01T21:30:00Z", "2026-12-02"
        )  # 03:00 IST on 12-03: after 02:00, never breaches
    early = ManualClock(datetime(2026, 12, 2, 5, 59, tzinfo=IST))
    assert freshness_breaches(db.pipeline, early) == []
    late = ManualClock(datetime(2026, 12, 2, 6, 1, tzinfo=IST))
    assert freshness_breaches(db.pipeline, late) == [("S012", "2026-12-01")]
    assert raise_freshness_alerts(db.pipeline, late) == 1
    assert raise_freshness_alerts(db.pipeline, late) == 0  # deduped
    with db.readonly.connect() as c:
        assert c.execute(text("SELECT code, severity FROM ops_alert")).all() == [
            ("FRESHNESS_BREACH", "WARN")
        ]
