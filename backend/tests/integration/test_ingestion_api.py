"""Data-engineering endpoints: ingestion summary/files/rejects, quality summary, rule matrix. Every figure is
cross-checked with separate SQL on the generated database."""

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
    db = tmp_path_factory.mktemp("ing-api") / "posrecon.db"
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
    for path in (
        "/ingestion/summary",
        "/ingestion/files",
        "/ingestion/rejects",
        "/quality/summary",
    ):
        assert anon.get(f"/api/v1{path}").status_code == 401


def test_summary_matches_raw_sql(client: FlaskClient, raw: sqlite3.Connection) -> None:
    s = get(client, "/ingestion/summary")
    a, b = s["range"]["from"], s["range"]["to"]
    day = "COALESCE(business_date, date(first_received_at))"
    where = f"WHERE {day} BETWEEN ? AND ?"
    files = raw.execute(f"SELECT count(*) FROM landing_source_file {where}", (a, b)).fetchone()[0]
    rejected = raw.execute(
        f"SELECT count(*) FROM landing_source_file {where} AND status = 'REJECTED'",
        (a, b),
    ).fetchone()[0]
    truncated = raw.execute(
        f"SELECT count(*) FROM landing_source_file {where} AND status = 'PARSED_INCOMPLETE'",
        (a, b),
    ).fetchone()[0]
    replays = raw.execute(
        "SELECT count(*) FROM landing_file_receipt r JOIN landing_source_file f USING (file_id) "
        f"WHERE r.is_replay = 1 AND {day} BETWEEN ? AND ?",
        (a, b),
    ).fetchone()[0]
    assert s["kpis"]["files"]["value"] == files > 0
    assert s["kpis"]["rejected"]["value"] == rejected
    assert s["kpis"]["truncated"]["value"] == truncated
    assert s["kpis"]["replays"]["value"] == replays
    assert s["kpis"]["accepted"]["value"] + truncated + rejected == files
    assert sum(d["files"] for d in s["daily"]) == files
    assert sum(r["count"] for r in s["rejects_by_reason"]) == rejected
    assert [r["code"] for r in s["rejects_by_reason"]] == [f"F0{i}" for i in range(1, 10)]
    assert [r["code"] for r in s["row_errors_by_code"]] == [f"E0{i}" for i in range(1, 8)]
    errs = raw.execute(
        "SELECT count(*) FROM landing_rejected_row x JOIN landing_source_file f USING (file_id) "
        f"WHERE {day} BETWEEN ? AND ?",
        (a, b),
    ).fetchone()[0]
    assert (
        s["kpis"]["row_errors"]["value"] == errs == sum(r["count"] for r in s["row_errors_by_code"])
    )
    assert 0 <= s["clean_pct10"] <= 1000


def test_files_filters_and_paging(client: FlaskClient) -> None:
    allf = get(client, "/ingestion/files?limit=5")
    assert allf["total"] == get(client, "/ingestion/summary")["kpis"]["files"]["value"]
    assert len(allf["items"]) == 5 and allf["next_offset"] == 5
    page2 = get(client, "/ingestion/files?limit=5&offset=5")
    assert {i["file_id"] for i in page2["items"]}.isdisjoint({i["file_id"] for i in allf["items"]})
    for status in ("PARSED", "PARSED_INCOMPLETE", "REJECTED"):
        got = get(client, f"/ingestion/files?status={status}&limit=200")
        assert all(i["status"] == status for i in got["items"])
    rej = get(client, "/ingestion/files?status=REJECTED&limit=200")
    assert all(i["reject_code"] and i["reject_title"] for i in rej["items"])
    rep = get(client, "/ingestion/files?flag=replayed&limit=200")
    assert all(i["replays"] > 0 for i in rep["items"])
    late = get(client, "/ingestion/files?flag=late&limit=200")
    assert all(i["late"] for i in late["items"])
    assert client.get("/api/v1/ingestion/files?status=NOPE").status_code == 422
    assert client.get("/api/v1/ingestion/files?limit=0").status_code == 422


def test_rejects_rows(client: FlaskClient) -> None:
    all_rows = get(client, "/ingestion/rejects?limit=200")
    assert all_rows["total"] == get(client, "/ingestion/summary")["kpis"]["row_errors"]["value"]
    for it in all_rows["items"]:
        assert it["code"].startswith("E") and it["title"]
    if all_rows["items"]:
        code = all_rows["items"][0]["code"]
        only = get(client, f"/ingestion/rejects?code={code}&limit=200")
        assert only["items"] and all(i["code"] == code for i in only["items"])


def test_quality_summary(client: FlaskClient, raw: sqlite3.Connection) -> None:
    s = get(client, "/quality/summary")
    ov = get(client, "/quality/overview")
    assert s["health"]["value"] == ov["health_score_pct10"]
    assert s["freshness"]["value"] == ov["freshness_pct10"]
    assert s["open_anomalies"]["value"] == sum(s["open_anomalies"]["by_severity"].values())
    assert [r["rule"] for r in s["rules"]] == [f"R0{i}" for i in range(1, 9)]
    assert [d["key"] for d in s["dimensions"]] == [
        "complete", "consistent", "valid", "timely", "unique", "integrity",
    ]  # fmt: skip
    last = raw.execute("SELECT max(run_id) FROM ops_pipeline_run").fetchone()[0]
    assert s["last_run"]["run_id"] == last
    assert s["rule_pass_daily"]


def test_rules_matrix(client: FlaskClient) -> None:
    by_day = get(client, "/quality/rules/matrix?by=day")
    by_store = get(client, "/quality/rules/matrix?by=store")
    rules = get(client, "/quality/rules")["items"]

    def total(m: dict, rule: str) -> int:  # type: ignore[type-arg]
        return sum(i["cells"].get(rule, {}).get("violations", 0) for i in m["items"])

    for r in rules:
        assert total(by_store, r["rule"]) == r["violations"]
        assert total(by_day, r["rule"]) == r["violations"]
    assert len(by_day["rules"]) == 8
    assert client.get("/api/v1/quality/rules/matrix?by=week").status_code == 422
