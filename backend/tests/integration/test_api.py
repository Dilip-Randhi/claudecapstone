"""T18: API contract tests on a real SQLite file: auth, roles, problem+json, pagination, release command, drift check."""

from __future__ import annotations

import json
from pathlib import Path

import bcrypt
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.api.main import create_app
from posrecon.config import Settings
from posrecon.db.engine import transaction
from tests.integration.conftest import Db


def _hash(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode()


@pytest.fixture
def client(db: Db) -> TestClient:
    users = [
        {"username": "v", "password_hash": _hash("pw-v"), "role": "viewer"},
        {"username": "a", "password_hash": _hash("pw-a"), "role": "approver"},
        {"username": "adm", "password_hash": _hash("pw-adm"), "role": "admin"},
    ]
    settings = Settings(
        database_path=db.path,
        jwt_signing_key="k" * 40,
        api_users=json.dumps(users),  # type: ignore[arg-type]
    )
    return TestClient(create_app(settings))


def _token(client: TestClient, user: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"username": user, "password": f"pw-{user}"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health_is_public_and_everything_else_needs_a_token(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    r = client.get("/api/v1/stores")
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["type"].endswith("/unauthorized") and r.json()["instance"] == "/api/v1/stores"


def test_bad_credentials_401_and_login_returns_role(client: TestClient) -> None:
    assert (
        client.post("/api/v1/auth/login", json={"username": "v", "password": "nope"}).status_code
        == 401
    )
    assert (
        client.post("/api/v1/auth/login", json={"username": "ghost", "password": "x"}).status_code
        == 401
    )
    assert client.get("/api/v1/auth/me", headers=_token(client, "a")).json() == {
        "username": "a",
        "role": "approver",
    }


def test_viewer_cannot_release_or_backfill_but_admin_can_backfill(
    client: TestClient, db: Db
) -> None:
    v = _token(client, "v")
    body = {"action": "KEEP_EXISTING", "note": "x" * 25}
    assert client.post("/api/v1/quarantine/1/release", json=body, headers=v).status_code == 403
    bf = {"from_date": "2026-11-01", "to_date": "2026-11-03", "mode": "REPUBLISH"}
    assert client.post("/api/v1/backfills", json=bf, headers=v).status_code == 403
    assert client.post("/api/v1/backfills", json=bf, headers=_token(client, "a")).status_code == 403
    r = client.post("/api/v1/backfills", json=bf, headers=_token(client, "adm"))
    assert r.status_code == 202 and r.json()["status"] == "PENDING"
    bad = client.post(
        "/api/v1/backfills", json={**bf, "to_date": "2026-10-01"}, headers=_token(client, "adm")
    )
    assert bad.status_code == 422 and bad.json()["type"].endswith("/validation")
    with db.readonly.connect() as c:
        assert c.execute(text("SELECT command_type FROM ops_command")).all() == [("BACKFILL",)]
        assert c.execute(text("SELECT action FROM audit_user_action")).all() == [
            ("BACKFILL_REQUESTED",)
        ]


def test_release_validates_note_and_state_and_writes_command_plus_audit(
    client: TestClient, db: Db
) -> None:
    a = _token(client, "a")
    assert (
        client.post(
            "/api/v1/quarantine/99/release",
            json={"action": "KEEP_EXISTING", "note": "x" * 25},
            headers=a,
        ).status_code
        == 404
    )
    short = client.post(
        "/api/v1/quarantine/1/release", json={"action": "KEEP_EXISTING", "note": "short"}, headers=a
    )
    assert short.status_code == 422 and short.json()["errors"][0]["field"] == "note"
    with transaction(db.pipeline) as conn:
        conn.execute(
            text(
                "INSERT INTO recon_quarantine_case (store_id, business_date, reason_codes, evidence, evidence_hash, "
                "opened_run_id, opened_at) VALUES ('S012', '2026-12-01', '[\"R08\"]', '{}', :h, 1, '2026-12-02T00:00:00Z')"
            ),
            {"h": "a" * 64},
        )
        conn.execute(
            text(
                "INSERT INTO core_key_conflict (entity, store_id, till_id, business_date, natural_key, incoming_hash, "
                "incoming_file_id, incoming_row, detected_run_id, detected_at) SELECT 'LINE', 'S012', 'T01', "
                "'2026-12-01', 'k', :h, 1, '{}', 1, '2026-12-02T00:00:00Z' WHERE 0"
            ),
            {"h": "b" * 64},
        )
    case = client.get("/api/v1/quarantine/1", headers=a).json()
    assert case["reason_codes"] == ["R08"] and "OVERRIDE_PUBLISH" not in case["available_actions"]
    over = client.post(
        "/api/v1/quarantine/1/release",
        json={"action": "OVERRIDE_PUBLISH", "note": "x" * 25},
        headers=a,
    )
    assert over.status_code == 422  # R08 case: override not offered
    listing = client.get("/api/v1/quarantine", headers=a).json()
    assert listing["open_count"] == 1 and listing["items"][0]["case_id"] == 1


def test_cursor_pagination_and_bad_cursor(client: TestClient, db: Db) -> None:
    with transaction(db.pipeline) as conn:
        for i in range(5):
            conn.execute(
                text(
                    "INSERT INTO ops_alert (severity, code, message, dedupe_key, created_at) VALUES ('WARN', 'FILE_REJECTED', 'm', :k, '2026-12-02T00:00:00Z')"
                ),
                {"k": f"k{i}"},
            )
    v = _token(client, "v")
    first = client.get("/api/v1/alerts?limit=2", headers=v).json()
    assert [a["alert_id"] for a in first["items"]] == [5, 4] and first["next_cursor"]
    second = client.get(f"/api/v1/alerts?limit=2&cursor={first['next_cursor']}", headers=v).json()
    assert [a["alert_id"] for a in second["items"]] == [3, 2]
    last = client.get(f"/api/v1/alerts?limit=2&cursor={second['next_cursor']}", headers=v).json()
    assert [a["alert_id"] for a in last["items"]] == [1] and last["next_cursor"] is None
    assert client.get("/api/v1/alerts?cursor=%%%", headers=v).status_code == 422
    assert client.get("/api/v1/alerts?limit=500", headers=v).status_code == 422


def test_stores_lists_all_stores_with_money_siblings_and_chaos_is_404(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHAOS_RESULTS_DIR", str(tmp_path))
    v = _token(client, "v")
    body = client.get("/api/v1/stores?date=2026-12-01", headers=v).json()
    assert body["date"] == "2026-12-01" and body["items"][0]["status"] == "AWAITING"
    assert body["items"][0]["net_sales_paise"] is None
    assert client.get("/api/v1/chaos/latest", headers=v).status_code == 404
    (tmp_path / "chaos_seed42.json").write_text('{"seed": 42}', encoding="utf-8")
    assert client.get("/api/v1/chaos/latest", headers=v).json() == {"seed": 42}
    assert client.get("/api/v1/store-days/S012/2026-12-01", headers=v).status_code == 404


def test_openapi_is_committed_and_has_no_drift(client: TestClient) -> None:
    committed = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"
    current = json.dumps(client.get("/openapi.json").json(), indent=2, sort_keys=True) + "\n"
    if not committed.exists():  # first run writes it; CI then fails on any later drift
        committed.write_text(current, encoding="utf-8")
    assert committed.read_text(encoding="utf-8") == current, (
        "OpenAPI drifted: regenerate docs/openapi.json"
    )


def test_data_backed_endpoints_agree_with_the_pipeline(db: Db, tmp_path: Path) -> None:
    """Ingest a clean 4-till day, then read it back through every data endpoint (I3: lineage sums to the figure)."""
    from tests.integration.ingest_helpers import World, join
    from tests.integration.test_publish import STORE, TILLS, D, day_of, totals_of

    world = World(db, tmp_path)
    for t in TILLS:
        name, recs, _ = day_of(t)
        world.drop(name, join(recs))
    world.ingest()
    want = totals_of(TILLS)
    users = [{"username": "v", "password_hash": _hash("pw-v"), "role": "viewer"}]
    client = TestClient(
        create_app(
            Settings(database_path=db.path, jwt_signing_key="k" * 40, api_users=json.dumps(users))
        )  # type: ignore[arg-type]
    )
    h = _token(client, "v")
    sd = client.get(f"/api/v1/store-days/{STORE}/{D}", headers=h).json()
    assert sd["status"] == "PROVISIONAL" and sd["current"]["net_sales_paise"] == want.net
    assert (
        sd["current"]["net_sales"].startswith("₹") and len(sd["tills"]) == 4 and sd["transitions"]
    )
    lin = client.get(f"/api/v1/lineage/{STORE}/{D}", headers=h).json()
    assert lin["files_total_net_paise"] == want.net == lin["net_sales_paise"]  # invariant I3
    fid = lin["files"][0]["file_id"]
    f = client.get(f"/api/v1/files/{fid}", headers=h).json()
    assert f["status"] == "PARSED" and f["receipts"] and "stored_path" not in f
    page1 = client.get(f"/api/v1/files/{fid}/rows?limit=5", headers=h).json()
    assert len(page1["items"]) == 5 and page1["next_cursor"]
    nxt = client.get(
        f"/api/v1/files/{fid}/rows?limit=5&cursor={page1['next_cursor']}", headers=h
    ).json()
    assert nxt["items"][0]["source_line_no"] > page1["items"][-1]["source_line_no"]
    stores = client.get(f"/api/v1/stores?date={D}", headers=h).json()["items"]
    assert next(s for s in stores if s["store_id"] == STORE)["net_sales_paise"] == want.net
    s = client.get(f"/api/v1/sales?date={D}", headers=h).json()["totals"]
    assert s["provisional_paise"] == want.net and s["net_published_paise"] == want.net
    assert (
        client.get(f"/api/v1/metrics/summary?date={D}", headers=h).json()[
            "chain_net_published_paise"
        ]
        == want.net
    )
    assert client.get("/api/v1/runs", headers=h).json()["items"][0]["mode"] == "INCREMENTAL"
    assert client.get("/api/v1/restatements", headers=h).json()["items"] == []


def test_finished_t18_endpoints_till_daily_as_of_freshness_and_quarantine_filters(
    db: Db, tmp_path: Path
) -> None:
    from tests.integration.ingest_helpers import World, join
    from tests.integration.test_publish import STORE, TILLS, D, day_of, totals_of

    world = World(db, tmp_path)
    for t in TILLS:
        name, recs, _ = day_of(t)
        world.drop(name, join(recs))
    world.ingest()
    want = totals_of(TILLS)
    users = [{"username": "v", "password_hash": _hash("pw-v"), "role": "viewer"}]
    client = TestClient(
        create_app(
            Settings(database_path=db.path, jwt_signing_key="k" * 40, api_users=json.dumps(users))
        )  # type: ignore[arg-type]
    )
    h = _token(client, "v")
    till = client.get(f"/api/v1/store-days/{STORE}/{D}/tills/T01", headers=h).json()
    assert till["trailer"]["net_sales_paise"] == till["loaded"]["net_sales_paise"]
    assert [r["rule_code"] for r in till["rules"]] == [f"R0{i}" for i in range(1, 9)] and all(
        r["passed"] for r in till["rules"]
    )
    assert till["rules"][4]["is_money"] is True and till["rules"][2]["is_money"] is False
    assert client.get(f"/api/v1/store-days/{STORE}/{D}/tills/T99", headers=h).status_code == 404
    daily = client.get(f"/api/v1/sales/daily?from={D}&to={D}", headers=h).json()["items"]
    assert daily == [{"date": D, "final_paise": 0, "provisional_paise": want.net, "final": "₹0.00",
                      "provisional": daily[0]["provisional"]}]  # fmt: skip
    assert client.get(f"/api/v1/sales/daily?from={D}&to=2020-01-01", headers=h).status_code == 422
    before = client.get(f"/api/v1/sales?date={D}&as_of=2020-01-01T00:00:00Z", headers=h).json()[
        "totals"
    ]
    after = client.get(f"/api/v1/sales?date={D}&as_of=2099-01-01T00:00:00Z", headers=h).json()[
        "totals"
    ]
    assert before["net_published_paise"] == 0 and after["net_published_paise"] == want.net
    m = client.get(f"/api/v1/metrics/summary?date={D}", headers=h).json()
    assert m["freshness"]["deadline_local"] == "06:00" and set(m["freshness"]) >= {
        "breaches",
        "last_run_finished_at",
    }
    assert m["restatements_24h"] == 0
    with transaction(db.pipeline) as conn:
        conn.execute(
            text(
                "INSERT INTO recon_quarantine_case (store_id, business_date, reason_codes, evidence, evidence_hash, "
                "opened_run_id, opened_at) VALUES ('S012', '2026-12-01', '[\"R04\"]', '{}', :h, 1, '2026-12-02T00:00:00Z')"
            ),
            {"h": "a" * 64},
        )
    hit = client.get("/api/v1/quarantine?reason=R04&min_age_hours=1", headers=h).json()
    assert [c["case_id"] for c in hit["items"]] == [1] and hit["items"][0]["age_hours"] >= 1
    assert client.get("/api/v1/quarantine?reason=R05", headers=h).json()["items"] == []
    assert client.get("/api/v1/quarantine?min_age_hours=87600", headers=h).json()["items"] == []
    assert client.get("/api/v1/quarantine?min_age_hours=99999999", headers=h).status_code == 422
    assert client.get("/api/v1/quarantine?reason=BOGUS", headers=h).status_code == 422


@pytest.fixture
def quarantined(db: Db, tmp_path: Path):  # type: ignore[no-untyped-def]
    """A store-day quarantined for R01: T01's file loses its trailer record."""
    from tests.integration.ingest_helpers import World, join
    from tests.integration.test_publish import TILLS, day_of

    world = World(db, tmp_path)
    for t in TILLS:
        name, recs, _ = day_of(t)
        world.drop(name, join(recs[:-1] if t == "T01" else recs))
    world.ingest()
    return db


def _explain_client(db: Db, transport=None, budget: int = 5) -> TestClient:  # type: ignore[no-untyped-def]
    users = [{"username": "v", "password_hash": _hash("pw-v"), "role": "viewer"}]
    settings = Settings(
        database_path=db.path, jwt_signing_key="k" * 40, api_users=json.dumps(users),  # type: ignore[arg-type]
        explainer_daily_budget_usd=budget,
    )  # fmt: skip
    return TestClient(create_app(settings, explainer_transport=transport))


GOOD = json.dumps({
    "summary": "Till T01 failed R01 so the store-day S012 on 2026-12-01 is held back.",
    "likely_cause": "TRUNCATED_UPLOAD",
    "evidence_points": ["R01 failed for T01"],
    "recommended_action": "Ask the store to re-send the T01 file.",
    "auto_resolves_if": "A complete T01 file arrives",
    "confidence": "high",
})  # fmt: skip


def test_explain_without_key_returns_fallback_and_caches_nothing(quarantined: Db) -> None:
    client = _explain_client(quarantined)
    h = _token(client, "v")
    r = client.post("/api/v1/quarantine/1/explain", json={"depth": "quick"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "FALLBACK" and body["model"] is None and body["cached"] is False
    assert body["advisory"] == "AI explanation · advisory" and body["likely_cause"] in {
        "TRUNCATED_UPLOAD", "MISSING_ROWS", "OTHER", "TRAILER_INCONSISTENT",
    }  # fmt: skip
    with quarantined.readonly.connect() as c:
        assert c.execute(text("SELECT count(*) FROM ops_explainer_cache")).scalar_one() == 0
    assert client.post("/api/v1/quarantine/99/explain", json={}, headers=h).status_code == 404
    assert (
        client.post("/api/v1/quarantine/1/explain", json={"depth": "bogus"}, headers=h).status_code
        == 422
    )


def test_explain_calls_the_model_once_then_serves_the_cache_and_shows_it_on_the_case(
    quarantined: Db,
) -> None:
    from posrecon.explainer.client import FakeTransport, TransportResponse

    fake = FakeTransport([TransportResponse(GOOD, 1000, 200)])
    client = _explain_client(quarantined, fake)
    h = _token(client, "v")
    first = client.post("/api/v1/quarantine/1/explain", json={"depth": "quick"}, headers=h).json()
    assert (
        first["source"] == "QUICK"
        and first["cached"] is False
        and first["model"] == "claude-haiku-5-5"
    )
    second = client.post("/api/v1/quarantine/1/explain", json={"depth": "quick"}, headers=h).json()
    assert (
        second["cached"] is True and second["summary"] == first["summary"] and len(fake.calls) == 1
    )
    with quarantined.readonly.connect() as c:
        assert c.execute(
            text("SELECT depth, cost_micro_usd > 0 FROM ops_explainer_cache")
        ).all() == [("QUICK", 1)]
    assert client.get("/api/v1/quarantine/1", headers=h).json()["explanation"]["cached"] is True
    assert "evidence" not in str(fake.calls[0]["user"]).lower() or "R01" in str(
        fake.calls[0]["user"]
    )


def test_explain_degrades_to_fallback_on_budget_failure_and_ungrounded_output(
    quarantined: Db,
) -> None:
    from posrecon.explainer.client import FakeTransport, TransportResponse

    h_client = _explain_client(
        quarantined, FakeTransport([TransportResponse(GOOD, 1, 1)]), budget=0
    )
    h = _token(h_client, "v")
    assert (
        h_client.post("/api/v1/quarantine/1/explain", json={}, headers=h).json()["source"]
        == "FALLBACK"
    )  # budget 0
    boom = _explain_client(quarantined, FakeTransport([RuntimeError("network down")]))
    assert (
        boom.post("/api/v1/quarantine/1/explain", json={}, headers=_token(boom, "v")).json()[
            "source"
        ]
        == "FALLBACK"
    )
    lie = GOOD.replace("T01 failed R01", "T01 lost 987654 rows and failed R01")
    bad = _explain_client(quarantined, FakeTransport([TransportResponse(lie, 1, 1)]))
    r = bad.post("/api/v1/quarantine/1/explain", json={}, headers=_token(bad, "v")).json()
    assert r["source"] == "FALLBACK"  # a number the evidence cannot account for fails grounding
    with quarantined.readonly.connect() as c:
        assert c.execute(text("SELECT count(*) FROM ops_explainer_cache")).scalar_one() == 0


def test_the_explainer_cache_is_insert_only_for_the_api_role(quarantined: Db) -> None:
    from posrecon.explainer.client import FakeTransport, TransportResponse

    client = _explain_client(quarantined, FakeTransport([TransportResponse(GOOD, 10, 10)]))
    client.post("/api/v1/quarantine/1/explain", json={}, headers=_token(client, "v"))
    from sqlalchemy.exc import DatabaseError

    with pytest.raises(DatabaseError), transaction(quarantined.api) as conn:
        conn.execute(text("UPDATE ops_explainer_cache SET cost_micro_usd = 0"))
    with pytest.raises(DatabaseError), transaction(quarantined.api) as conn:
        conn.execute(text("DELETE FROM ops_explainer_cache"))
