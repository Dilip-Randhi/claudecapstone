"""P2: quality and finance endpoints. Every figure is recomputed with separate SQL on the seeded database."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import bcrypt
import pytest

pytest.importorskip("flask")
from flask.testing import FlaskClient

from backend.api.main import create_app
from backend.api.quality import bucket_py, bucket_sql, pct10
from posrecon.config import Settings


def _hash(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode()


@pytest.fixture(scope="module")
def raw(generated_db: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(f"file:{generated_db.as_posix()}?mode=ro", uri=True)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def client(generated_db: Path, tmp_path_factory: pytest.TempPathFactory) -> FlaskClient:
    db = tmp_path_factory.mktemp("api") / "posrecon.db"
    shutil.copy(generated_db, db)
    users = [{"username": "v", "password_hash": _hash("pw-v"), "role": "viewer"}]
    settings = Settings(
        database_path=db,
        jwt_signing_key="k" * 40,
        api_users=json.dumps(users),  # type: ignore[arg-type]
    )
    c = create_app(settings).test_client()
    token = c.post("/api/v1/auth/login", json={"username": "v", "password": "pw-v"}).get_json()[
        "access_token"
    ]
    c.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return c


def get(client: FlaskClient, path: str) -> dict:  # type: ignore[type-arg]
    r = client.get(f"/api/v1{path}")
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()  # type: ignore[no-any-return]


def test_endpoints_need_a_token(client: FlaskClient) -> None:
    anon = client.application.test_client()
    for path in ("/dates", "/quality/overview", "/finance/overview", "/pipeline/health"):
        assert anon.get(f"/api/v1{path}").status_code == 401


def test_dates_equal_the_dates_with_data(client: FlaskClient, raw: sqlite3.Connection) -> None:
    expected = [
        r[0]
        for r in raw.execute(
            "SELECT DISTINCT business_date FROM recon_store_day_state WHERE tills_received > 0 ORDER BY 1"
        )
    ]
    body = get(client, "/dates")
    assert [d["date"] for d in body["dates"]] == expected
    assert body["min"] == expected[0] and body["max"] == expected[-1]


def test_range_before_from_is_a_problem(client: FlaskClient) -> None:
    r = client.get("/api/v1/quality/overview?from=2026-12-05&to=2026-12-01")
    assert r.status_code == 422 and r.headers["content-type"].startswith("application/problem+json")


def test_bucketing_of_week_month_quarter_year(raw: sqlite3.Connection) -> None:
    cases = {
        "2026-12-02": {
            "week": "2026-11-30",
            "month": "2026-12-01",
            "quarter": "2026-Q4",
            "year": "2026",
        },
        "2026-01-04": {
            "week": "2025-12-29",
            "month": "2026-01-01",
            "quarter": "2026-Q1",
            "year": "2026",
        },
        "2026-04-01": {
            "week": "2026-03-30",
            "month": "2026-04-01",
            "quarter": "2026-Q2",
            "year": "2026",
        },
        "2026-09-30": {
            "week": "2026-09-28",
            "month": "2026-09-01",
            "quarter": "2026-Q3",
            "year": "2026",
        },
    }
    for day, want in cases.items():
        for grain, label in want.items():
            sql = "SELECT " + bucket_sql("?", grain)  # type: ignore[arg-type]
            got = raw.execute(sql.replace("?", f"'{day}'")).fetchone()[0]
            assert got == label, (day, grain)


def test_python_and_sql_bucketing_agree_for_every_day(raw: sqlite3.Connection) -> None:
    from datetime import date, timedelta

    day = date(2025, 12, 20)
    while day <= date(2027, 1, 10):
        for grain in ("week", "month", "quarter", "year"):
            sql = "SELECT " + bucket_sql(f"'{day.isoformat()}'", grain)  # type: ignore[arg-type]
            assert raw.execute(sql).fetchone()[0] == bucket_py(day.isoformat(), grain), (day, grain)  # type: ignore[arg-type]
        day += timedelta(days=1)


def test_pct10_is_integer_tenths() -> None:
    assert pct10(1, 3) == 333 and pct10(0, 0) == 1000 and pct10(5, 5) == 1000


def _clean_net(raw: sqlite3.Connection) -> int:
    return int(
        raw.execute(
            "SELECT COALESCE(sum(p.net_sales_paise), 0) FROM publish_store_day_sales p "
            "JOIN recon_store_day_state s ON s.store_id = p.store_id AND s.business_date = p.business_date "
            "WHERE p.superseded_at IS NULL AND s.status IN ('PROVISIONAL', 'FINAL')"
        ).fetchone()[0]
    )


def test_finance_totals_equal_clean_published_only(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    body = get(client, "/finance/overview")
    assert body["totals"]["net_sales_paise"] == _clean_net(raw)
    totals = body["totals"]
    assert (
        totals["cash_paise"] + totals["card_paise"] + totals["upi_paise"]
        == totals["net_sales_paise"]
    )


def test_excluded_days_are_exactly_the_quarantined_set(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    want = {
        (r[0], r[1])
        for r in raw.execute(
            "SELECT store_id, business_date FROM recon_store_day_state WHERE status = 'QUARANTINED'"
        )
    }
    body = get(client, "/finance/overview")
    got = {(i["store_id"], i["business_date"]) for i in body["excluded"]["items"]}
    assert got == want and body["excluded"]["store_days"] == len(want)


@pytest.mark.parametrize("grain", ["day", "week", "month", "quarter", "year"])
def test_every_grain_ties_out_to_the_clean_total(
    client: FlaskClient, raw: sqlite3.Connection, grain: str
) -> None:
    fin = get(client, f"/finance/overview?grain={grain}")
    assert sum(t["net_sales_paise"] for t in fin["trend"]) == _clean_net(raw)
    trends = get(client, f"/quality/trends?grain={grain}")
    assert sum(t["net_sales_paise"] for t in trends["items"]) == _clean_net(raw)
    lo, hi = fin["range"]["from"], fin["range"]["to"]
    daily = get(client, f"/sales/daily?from={lo}&to={hi}&grain={grain}")
    assert sum(d["final_paise"] + d["provisional_paise"] for d in daily["items"]) == _clean_net(raw)


def test_store_filter_totals_add_up_to_the_chain(client: FlaskClient) -> None:
    chain = get(client, "/finance/overview")["totals"]["net_sales_paise"]
    stores = get(client, "/finance/overview")["ranking"]
    assert sum(s["net_sales_paise"] for s in stores) == chain
    one = stores[0]["store_id"]
    assert (
        get(client, f"/finance/overview?store={one}")["totals"]["net_sales_paise"]
        == stores[0]["net_sales_paise"]
    )


def test_rule_pass_rates_match_an_independent_recompute(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    latest: dict[tuple[str, str, str, str], tuple[int, int]] = {}
    for store, till, day, rule, passed, run in raw.execute(
        "SELECT store_id, till_id, business_date, rule_code, passed, run_id FROM recon_check_result"
    ):
        key = (store, till, day, rule)
        if key not in latest or run > latest[key][1]:
            latest[key] = (passed, run)
    body = {r["rule"]: r for r in get(client, "/quality/rules")["items"]}
    assert set(body) == {f"R0{i}" for i in range(1, 9)}
    for rule, row in body.items():
        mine = [v[0] for k, v in latest.items() if k[3] == rule]
        assert row["evaluated"] == len(mine) and row["passed"] == sum(mine)
    assert body["R01"]["evaluated"] > 0 and any(r["violations"] for r in body.values())


def test_profile_counts_match_the_landing_tables(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    body = get(client, "/quality/profile")
    n_files = raw.execute(
        "SELECT count(*) FROM landing_source_file WHERE business_date IS NOT NULL"
    ).fetchone()[0]
    assert body["files"]["files"] == n_files
    replays = raw.execute(
        "SELECT count(*) FROM landing_file_receipt r JOIN landing_source_file f USING (file_id) "
        "WHERE r.is_replay = 1 AND f.business_date IS NOT NULL"
    ).fetchone()[0]
    assert body["receipts"]["replays"] == replays
    truncated = raw.execute(
        "SELECT count(*) FROM landing_source_file WHERE status = 'PARSED_INCOMPLETE' AND business_date IS NOT NULL"
    ).fetchone()[0]
    assert body["files"]["truncated"] == truncated
    assert body["raw_vs_published"]["raw_files"] == n_files


def test_open_anomalies_match_open_cases(client: FlaskClient, raw: sqlite3.Connection) -> None:
    open_cases = raw.execute(
        "SELECT count(*) FROM recon_quarantine_case WHERE status = 'OPEN'"
    ).fetchone()[0]
    body = get(client, "/quality/anomalies?limit=200")
    q_open = [i for i in body["items"] if i["id"].startswith("Q-") and i["status"] == "OPEN"]
    assert len(q_open) == open_cases
    kinds = {i["kind"] for i in q_open}
    assert {"DUPLICATE_CONFLICT", "TRUNCATED", "FINANCIAL_MISMATCH"} <= kinds
    assert get(client, "/quality/overview")["open_anomalies"] == open_cases


def test_scores_are_bounded_and_overall_matches_overview(client: FlaskClient) -> None:
    body = get(client, "/quality/scores")
    assert body["items"]
    for item in body["items"]:
        for key, value in item.items():
            if key.endswith("_pct10"):
                assert 0 <= value <= 1000, (item["store_id"], key)
    ov = get(client, "/quality/overview")
    assert ov["health_score_pct10"] == body["overall"]["health_pct10"]
    assert ov["rule_coverage_pct10"] == 1000


def test_pipeline_health_runs_match_the_run_table(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    n, ok = raw.execute(
        "SELECT count(*), sum(status = 'SUCCEEDED') FROM ops_pipeline_run"
    ).fetchone()
    body = get(client, "/pipeline/health")
    assert body["runs"]["n"] == n and body["runs"]["ok"] == ok
    assert body["arrivals"]["on_time"] + body["arrivals"]["late"] == body["arrivals"]["files"]


def test_override_publish_is_never_offered(client: FlaskClient, raw: sqlite3.Connection) -> None:
    ids = [
        r[0] for r in raw.execute("SELECT case_id FROM recon_quarantine_case WHERE status = 'OPEN'")
    ]
    assert ids
    for case_id in ids:
        actions = get(client, f"/quarantine/{case_id}")["available_actions"]
        assert "OVERRIDE_PUBLISH" not in actions


def test_the_raw_landing_data_is_untouched_by_reads(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    before = raw.execute(
        "SELECT count(*), COALESCE(sum(size_bytes), 0) FROM landing_source_file"
    ).fetchone()
    for path in (
        "/quality/overview",
        "/quality/profile",
        "/finance/overview",
        "/quality/anomalies",
    ):
        get(client, path)
    assert (
        raw.execute(
            "SELECT count(*), COALESCE(sum(size_bytes), 0) FROM landing_source_file"
        ).fetchone()
        == before
    )
