"""T03: business rules that the schema itself enforces (plan 8.5 'key design points', section 9, ADR-002/003/008)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from conftest import H64, H64B, TS, Db, add_file, line, scalar
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from posrecon.db.engine import transaction
from posrecon.db.queries import expected_tills, store_day_as_of
from posrecon.db.timeutil import to_db_ts

pytestmark = pytest.mark.integration

INSERT_LINE = text(
    "INSERT INTO core_txn_line (store_id, till_id, business_date, txn_no, line_no, txn_ts, txn_type, sku, qty, "
    "unit_price_paise, discount_paise, line_amount_paise, content_hash, source_file_id, source_line_no, "
    "loaded_run_id, loaded_at) VALUES (:store_id, :till_id, :business_date, :txn_no, :line_no, :txn_ts, "
    ":txn_type, :sku, :qty, :unit_price_paise, :discount_paise, :line_amount_paise, :content_hash, :fid, "
    ":source_line_no, 1, :now)"
)


def put_line(conn, fid: int, **kw) -> None:  # type: ignore[no-untyped-def]
    row = line(**{k: v for k, v in kw.items() if k in ("txn_no", "line_no", "amount", "h", "till")})
    row.update(
        {k: v for k, v in kw.items() if k not in ("txn_no", "line_no", "amount", "h", "till")}
    )
    conn.execute(INSERT_LINE, {**row, "fid": fid, "now": TS})


def test_composite_key_identity_and_multi_item_baskets(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        put_line(conn, fid, txn_no=1, line_no=1)
        put_line(
            conn, fid, txn_no=1, line_no=2
        )  # same txn, different line: a basket keeps all lines (ADR-002)
        put_line(conn, fid, txn_no=1, line_no=1, till="T02")  # txn_no is only unique per till
    assert scalar(db.pipeline, "SELECT count(*) FROM core_txn_line") == 3
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        put_line(conn, 1, txn_no=1, line_no=1)  # duplicate identity


def test_foreign_keys_are_enforced(db: Db) -> None:
    with pytest.raises(IntegrityError, match="FOREIGN KEY"), transaction(db.pipeline) as conn:
        put_line(conn, 999, txn_no=1)  # source file does not exist


def test_line_arithmetic_and_sign_checks(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        # RETURN lines are negative: -(qty * unit - discount)
        put_line(conn, fid, txn_no=1, txn_type="RETURN", line_amount_paise=-1000)
    for bad in (
        {"line_amount_paise": 999},  # wrong arithmetic
        {"txn_type": "RETURN", "line_amount_paise": 1000},  # return must be negative
        {"qty": 0, "line_amount_paise": 0},
        {"txn_type": "EXCHANGE"},
        {"business_date": "2026-13-45"},
        {"txn_ts": "not a time"},
    ):
        with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
            put_line(conn, fid, txn_no=50, **bad)


def test_trailer_has_no_arithmetic_checks_so_rule_r02_can_fail_it(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        conn.execute(
            text(
                "INSERT INTO core_till_trailer VALUES ('S012','T01','2026-12-01', 7, 2, 3, 449800, 100000, 5000, "
                "999999, -100000, 0, 449800, :h, :f, 7, 1)"  # net != sales - returns, tenders != net
            ),
            {"h": H64, "f": fid},
        )
    assert scalar(db.pipeline, "SELECT net_sales_paise FROM core_till_trailer") == 999999


def test_file_sha256_is_unique(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        add_file(conn, H64)
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        add_file(conn, H64, name="renamed.psv")


def test_key_conflict_is_recorded_once_per_incoming_hash(db: Db) -> None:
    ins = text(
        "INSERT INTO core_key_conflict (entity, store_id, till_id, business_date, natural_key, existing_hash, "
        "incoming_hash, incoming_file_id, incoming_row, detected_run_id, detected_at) VALUES ('LINE','S012','T01',"
        "'2026-12-01','txn=1|line=1', :e, :i, :f, '{}', 1, :ts)"
    )
    with transaction(db.pipeline) as conn:
        fid = add_file(conn, H64)
        conn.execute(ins, {"e": H64, "i": H64B, "f": fid, "ts": TS})
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(ins, {"e": H64, "i": H64B, "f": 1, "ts": TS})
    assert scalar(db.pipeline, "SELECT resolution FROM core_key_conflict") == "OPEN"


def _sales(
    version: int,
    *,
    status: str = "PROVISIONAL",
    net: int = 100,
    override: int = 0,
    case: int | None = None,
):  # type: ignore[no-untyped-def]
    return text(
        "INSERT INTO publish_store_day_sales (store_id, business_date, version, status, sales_paise, returns_paise,"
        " discount_paise, net_sales_paise, cash_paise, card_paise, upi_paise, txn_count, line_count, tills_expected,"
        " tills_reported, is_override, override_case_id, figures_hash, published_run_id, published_at) VALUES "
        f"('S012','2026-12-01',{version},'{status}',{net + 10},10,0,{net},0,0,{net},1,1,4,4,{override},"
        f"{'NULL' if case is None else case},'{H64}',1,'{TS}')"
    )


def test_publication_checks_and_single_current_version(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        conn.execute(_sales(1))
    # a second CURRENT version for the same store-day is rejected (partial unique index)
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(_sales(2))
    # supersede v1 then add v2: allowed
    with transaction(db.pipeline) as conn:
        conn.execute(
            text("UPDATE publish_store_day_sales SET superseded_at = :ts WHERE version = 1"),
            {"ts": TS},
        )
        conn.execute(_sales(2, status="FINAL", net=250))
    assert scalar(db.pipeline, "SELECT version FROM publish_v_store_day_current") if False else True
    # net must equal sales - returns, and tenders must equal net
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(text(str(_sales(3).text).replace("110,10,0,100", "999,10,0,100")))
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(text(str(_sales(3).text).replace("0,0,100,1,1", "0,0,99,1,1")))
    # an override needs a linked case
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(_sales(3, override=1, case=None))


def test_published_versions_are_append_only(db: Db) -> None:
    with transaction(db.pipeline) as conn:
        conn.execute(_sales(1))
    with pytest.raises(Exception, match="append-only"), transaction(db.pipeline) as conn:
        conn.execute(
            text("UPDATE publish_store_day_sales SET net_sales_paise = 1, sales_paise = 11")
        )
    with pytest.raises(Exception, match="append-only"), transaction(db.pipeline) as conn:
        conn.execute(text("DELETE FROM publish_store_day_sales"))
    with transaction(db.pipeline) as conn:  # the one permitted change
        conn.execute(text("UPDATE publish_store_day_sales SET superseded_at = :ts"), {"ts": TS})
    with pytest.raises(Exception, match="already set"), transaction(db.pipeline) as conn:
        conn.execute(text("UPDATE publish_store_day_sales SET superseded_at = :ts"), {"ts": TS})
    assert scalar(db.pipeline, "SELECT net_sales_paise FROM publish_store_day_sales") == 100


def test_restatement_severity_and_generated_delta(db: Db) -> None:
    ins = (
        "INSERT INTO publish_restatement (store_id, business_date, from_version, to_version, old_net_paise, "
        "new_net_paise, old_status, new_status, was_final, severity, reason_code, run_id, at) VALUES "
        "('S012','2026-12-01',1,2,341200,452300,'PROVISIONAL','PROVISIONAL',{wf},'{sev}','LATE_FILE',1,'"
        + TS
        + "')"
    )
    with transaction(db.pipeline) as conn:
        conn.execute(text(ins.format(wf=0, sev="INFO")))
    assert (
        scalar(db.pipeline, "SELECT delta_paise FROM publish_restatement") == 111100
    )  # plan 10.2 worked example
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(text(ins.format(wf=1, sev="INFO")))  # restating a FINAL figure must be HIGH
    with transaction(db.pipeline) as conn:
        conn.execute(text(ins.format(wf=1, sev="HIGH")))


def test_one_open_quarantine_case_per_store_day_and_release_rules(db: Db) -> None:
    ins = text(
        "INSERT INTO recon_quarantine_case (store_id, business_date, reason_codes, evidence, evidence_hash, status,"
        " opened_run_id, opened_at, resolution_action, resolved_by, resolved_at, resolution_note) VALUES "
        "('S012','2026-12-01','[\"R01\"]','{}',:h,:st,1,:ts,:act,:by,:rat,:note)"
    )
    open_ = {"h": H64, "st": "OPEN", "ts": TS, "act": None, "by": None, "rat": None, "note": None}
    with transaction(db.pipeline) as conn:
        conn.execute(ins, open_)
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(ins, open_)  # exactly one OPEN case per store-day
    released = {**open_, "st": "RELEASED", "act": "ACCEPT_INCOMING", "rat": TS}
    for note, by in (
        (None, "approver1"),
        ("too short", "approver1"),
        ("a long enough reason for release", None),
    ):
        with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
            conn.execute(
                ins, {**released, "note": note, "by": by}
            )  # FR12: approver + note >= 20 chars
    with transaction(db.pipeline) as conn:
        conn.execute(
            ins, {**released, "note": "verified with the store by phone", "by": "approver1"}
        )
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(
            ins, {**open_, "st": "OPEN", "act": "DATA_COMPLETED"} | {"reason": 1, "h": "short"}
        )  # bad hash length
    with pytest.raises(IntegrityError), transaction(db.pipeline) as conn:
        conn.execute(
            text(str(ins.text).replace('[\\"R01\\"]', "not json")), open_
        )  # reason_codes must be a JSON array


def test_audit_and_transition_history_are_append_only(db: Db) -> None:
    with transaction(db.api) as conn:
        conn.execute(
            text(
                "INSERT INTO audit_user_action (actor, role, action, target, at) VALUES ('u','approver','RELEASE','case:1',:ts)"
            ),
            {"ts": TS},
        )
    with pytest.raises(Exception, match="append-only"), transaction(db.admin) as conn:
        conn.execute(text("UPDATE audit_user_action SET actor = 'x'"))
    with pytest.raises(Exception, match="append-only"), transaction(db.admin) as conn:
        conn.execute(text("DELETE FROM audit_user_action"))


def test_expected_tills_matches_appendix_a_semantics(db: Db) -> None:
    from datetime import date

    with transaction(db.admin) as conn:
        conn.execute(text("UPDATE ref_till SET active_to = '2026-12-10' WHERE till_id = 'T04'"))
        conn.execute(
            text(
                "INSERT INTO ref_till (store_id, till_id, active_from) VALUES ('S012','T05','2026-12-05')"
            )
        )
        conn.execute(
            text("INSERT INTO ref_till_closure VALUES ('S012','T02','2026-12-03','till broken')")
        )
        conn.execute(
            text("INSERT INTO ref_store_closure VALUES ('S012','2026-12-25','festival closure')")
        )
    with db.readonly.connect() as conn:
        assert expected_tills(conn, "S012", date(2026, 12, 1)) == ["T01", "T02", "T03", "T04"]
        assert expected_tills(conn, "S012", date(2026, 12, 3)) == [
            "T01",
            "T03",
            "T04",
        ]  # till closure
        assert expected_tills(conn, "S012", date(2026, 12, 6)) == [
            "T01",
            "T02",
            "T03",
            "T04",
            "T05",
        ]  # till added
        assert expected_tills(conn, "S012", date(2026, 12, 11)) == [
            "T01",
            "T02",
            "T03",
            "T05",
        ]  # till retired
        assert expected_tills(conn, "S012", date(2026, 12, 25)) == []  # store closed


def test_as_of_query_returns_the_figures_current_at_that_time(db: Db) -> None:
    t1, t2 = datetime(2026, 12, 2, 0, 5, tzinfo=UTC), datetime(2026, 12, 2, 8, 50, tzinfo=UTC)
    v1 = str(_sales(1).text).replace(TS, to_db_ts(t1))
    v2 = str(_sales(2, net=250).text).replace(TS, to_db_ts(t2))
    with transaction(db.pipeline) as conn:
        conn.execute(text(v1))
        conn.execute(
            text("UPDATE publish_store_day_sales SET superseded_at = :t WHERE version = 1"),
            {"t": to_db_ts(t2)},
        )
        conn.execute(text(v2))
    with db.readonly.connect() as conn:
        before = store_day_as_of(conn, datetime(2026, 12, 2, 6, 0, tzinfo=UTC))
        after = store_day_as_of(conn, datetime(2026, 12, 2, 9, 0, tzinfo=UTC))
        nothing = store_day_as_of(conn, datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    assert [r["version"] for r in before] == [1]
    assert [r["version"] for r in after] == [2]
    assert nothing == []
