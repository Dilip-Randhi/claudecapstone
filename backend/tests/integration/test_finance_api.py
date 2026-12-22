"""Finance dashboard, restatements and as-of endpoints plus the extended /stores payload. Every figure is
recomputed with separate SQL on the seeded database; exact integer arithmetic throughout."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import bcrypt
import pytest

pytest.importorskip("flask")
from flask.testing import FlaskClient

from backend.api.finance import basket, pct_label, ratio10
from backend.api.main import create_app
from posrecon.config import Settings


@pytest.fixture(scope="module")
def raw(generated_db: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(f"file:{generated_db.as_posix()}?mode=ro", uri=True)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def client(generated_db: Path, tmp_path_factory: pytest.TempPathFactory) -> FlaskClient:
    db = tmp_path_factory.mktemp("fin-api") / "posrecon.db"
    shutil.copy(generated_db, db)
    pw = bcrypt.hashpw(b"pw-v", bcrypt.gensalt(4)).decode()
    users = [{"username": "v", "password_hash": pw, "role": "viewer"}]
    settings = Settings(database_path=db, jwt_signing_key="k" * 40, api_users=json.dumps(users))  # type: ignore[arg-type]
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


CLEAN = (
    "FROM publish_store_day_sales p JOIN recon_store_day_state s ON s.store_id = p.store_id "
    "AND s.business_date = p.business_date AND s.status IN ('PROVISIONAL', 'FINAL') "
    "WHERE p.superseded_at IS NULL AND p.business_date BETWEEN ? AND ?"
)


def test_helpers_are_exact_and_null_safe() -> None:
    assert ratio10(1, 3) == 333
    assert ratio10(-1, 3) == -333
    assert ratio10(5, 0) is None
    assert pct_label(1234, signed=True) == "+123.4%"
    assert pct_label(-5, signed=True) == "-0.5%"
    assert pct_label(None) is None
    assert basket(100, 0) is None
    assert basket(101, 2) == 51  # rounds half up, integer paise


def test_endpoints_need_a_token(client: FlaskClient) -> None:
    anon = client.application.test_client()
    for path in ("/finance/dashboard", "/finance/restatements", "/finance/as-of?as_of=2026-01-01"):
        assert anon.get(f"/api/v1{path}").status_code == 401


def test_dashboard_kpis_match_independent_sql(client: FlaskClient, raw: sqlite3.Connection) -> None:
    d = get(client, "/finance/dashboard")
    a, b = d["range"]["from"], d["range"]["to"]
    net, sales, ret, cash, card, upi, txn = raw.execute(
        f"SELECT sum(p.net_sales_paise), sum(p.sales_paise), sum(p.returns_paise), sum(p.cash_paise), "
        f"sum(p.card_paise), sum(p.upi_paise), sum(p.txn_count) {CLEAN}",
        (a, b),
    ).fetchone()
    k = d["kpis"]
    assert k["net_sales"]["value_paise"] == net
    assert k["gross_sales"]["value_paise"] == sales
    assert k["returns"]["value_paise"] == ret and net == sales - ret
    assert k["returns"]["rate"]["pct10"] == ratio10(ret, sales)
    assert k["transactions"]["value"] == txn
    assert k["avg_basket"]["value_paise"] == basket(net, txn)
    c = k["collected"]
    assert (c["cash_paise"], c["card_paise"], c["upi_paise"]) == (cash, card, upi)
    assert c["total_paise"] == net  # collected = net sales
    assert k["net_sales"]["value"].startswith("\u20b9")
    # sparkline buckets are the daily series and add up to the total
    assert sum(p["value"] for p in k["net_sales"]["spark"]) == net


def test_dashboard_trust_and_held_back(client: FlaskClient, raw: sqlite3.Connection) -> None:
    d = get(client, "/finance/dashboard")
    a, b = d["range"]["from"], d["range"]["to"]
    counts = dict(
        raw.execute(
            "SELECT status, count(*) FROM recon_store_day_state WHERE business_date BETWEEN ? AND ? GROUP BY status",
            (a, b),
        ).fetchall()
    )
    t = d["kpis"]["trust"]
    assert t["final_days"] == counts.get("FINAL", 0)
    assert t["provisional_days"] == counts.get("PROVISIONAL", 0)
    assert t["held_back_days"] == counts.get("QUARANTINED", 0)
    assert t["total_days"] == sum(counts.values())
    held = raw.execute(
        "SELECT COALESCE(sum(p.net_sales_paise), 0) FROM recon_store_day_state s JOIN publish_store_day_sales p "
        "ON p.store_id = s.store_id AND p.business_date = s.business_date AND p.superseded_at IS NULL "
        "WHERE s.status = 'QUARANTINED' AND s.business_date BETWEEN ? AND ?",
        (a, b),
    ).fetchone()[0]
    assert t["held_back_paise"] == held
    assert t["final_share"]["pct10"] == ratio10(t["final_days"], t["total_days"])


def test_period_over_period_uses_equal_length_preceding_range(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    hi = date.fromisoformat(get(client, "/finance/dashboard")["range"]["to"])
    a, b = (hi - timedelta(days=2)).isoformat(), hi.isoformat()
    d = get(client, f"/finance/dashboard?from={a}&to={b}")
    pa, pb = (hi - timedelta(days=5)).isoformat(), (hi - timedelta(days=3)).isoformat()
    assert d["previous"]["from"] == pa and d["previous"]["to"] == pb
    prev_net = raw.execute(f"SELECT sum(p.net_sales_paise) {CLEAN}", (pa, pb)).fetchone()[0]
    cur_net = d["kpis"]["net_sales"]["value_paise"]
    assert d["previous"]["has_data"] is True
    assert d["kpis"]["net_sales"]["prev_paise"] == prev_net
    assert d["kpis"]["net_sales"]["delta_paise"] == cur_net - prev_net
    assert d["kpis"]["net_sales"]["delta_pct10"] == ratio10(cur_net - prev_net, prev_net)


def test_no_previous_period_gives_null_deltas(client: FlaskClient) -> None:
    d = get(client, "/finance/dashboard")  # the whole dataset: nothing precedes it
    assert d["previous"]["has_data"] is False
    n = d["kpis"]["net_sales"]
    assert n["prev_paise"] is None and n["delta_paise"] is None and n["delta_pct10"] is None


def test_filters_region_and_store_cross_filter(
    client: FlaskClient, raw: sqlite3.Connection
) -> None:
    d = get(client, "/finance/dashboard")
    region = d["regions"][0]["region"]
    r = get(client, f"/finance/dashboard?region={region}")
    assert r["kpis"]["net_sales"]["value_paise"] == d["regions"][0]["net_sales_paise"]
    assert [x["region"] for x in r["regions"]] == [
        x["region"] for x in d["regions"]
    ]  # comparison stays whole
    assert r["regions"] == d["regions"]
    store = d["ranking"][0]["store_id"]
    s = get(client, f"/finance/dashboard?store={store}")
    assert s["kpis"]["net_sales"]["value_paise"] == d["ranking"][0]["net_sales_paise"]
    assert [x["store_id"] for x in s["heatmap"]["stores"]] == [store]


def test_ranking_regions_and_heatmap_shape(client: FlaskClient) -> None:
    d = get(client, "/finance/dashboard?grain=week")
    nets = [r["net_sales_paise"] for r in d["ranking"]]
    assert nets == sorted(nets, reverse=True)
    assert (
        sum(nets)
        == d["kpis"]["net_sales"]["value_paise"]
        == sum(r["net_sales_paise"] for r in d["regions"])
    )
    assert sum(t["net_sales_paise"] for t in d["trend"]) == d["kpis"]["net_sales"]["value_paise"]
    h = d["heatmap"]
    assert h["dates"] == sorted(h["dates"])
    for st in h["stores"]:
        assert len(st["cells"]) == len(h["dates"])
        assert {c["status"] for c in st["cells"]} <= {
            "AWAITING",
            "PROVISIONAL",
            "FINAL",
            "QUARANTINED",
        }


def test_restatements_summary_and_filters(client: FlaskClient, raw: sqlite3.Connection) -> None:
    d = get(client, "/finance/restatements")
    n, impact = raw.execute(
        "SELECT count(*), COALESCE(sum(new_net_paise - old_net_paise), 0) FROM publish_restatement"
    ).fetchone()
    assert d["summary"]["count"] == n
    assert d["summary"]["net_impact_paise"] == impact
    assert len(d["items"]) == min(n, 200)
    high = get(client, "/finance/restatements?severity=HIGH")
    assert all(i["severity"] == "HIGH" for i in high["items"])
    assert (
        high["summary"]["count"] == n
    )  # the summary covers the scope; the severity filter narrows the list
    if d["items"]:
        store = d["items"][0]["store_id"]
        one = get(client, f"/finance/restatements?store={store}")
        assert {i["store_id"] for i in one["items"]} == {store}


def test_as_of_compares_then_with_now(client: FlaskClient) -> None:
    now = get(client, "/finance/as-of?as_of=2999-01-01T00:00:00Z")
    assert now["changed_count"] == 0 and now["difference"]["net_published_paise"] == 0
    assert now["then"] == now["now"]
    early = get(client, "/finance/as-of?as_of=2000-01-01T00:00:00Z")
    assert early["then"]["net_published_paise"] == 0
    assert early["difference"]["net_published_paise"] == early["now"]["net_published_paise"]
    assert client.get("/api/v1/finance/as-of").status_code == 422


def test_stores_expose_collected_and_split(client: FlaskClient, raw: sqlite3.Connection) -> None:
    d = get(client, "/stores")
    published = [s for s in d["items"] if s["net_sales_paise"] is not None]
    assert published
    for s in published:
        assert (
            s["collected_paise"]
            == s["cash_paise"] + s["card_paise"] + s["upi_paise"]
            == s["net_sales_paise"]
        )
        assert s["collected"] and s["cash"] and s["card"] and s["upi"]
    idle = [s for s in d["items"] if s["net_sales_paise"] is None]
    for s in idle:
        assert s["collected_paise"] is None and s["collected"] is None
