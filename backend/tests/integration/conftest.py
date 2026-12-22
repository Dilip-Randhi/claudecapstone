"""Shared fixtures for SQLite integration tests: real database files, real Alembic migrations, all four roles."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from posrecon.db.engine import create_db_engine, transaction
from posrecon.db.init import init_database
from posrecon.db.roles import DbRole
from posrecon.db.timeutil import to_db_ts

NOW = datetime(2026, 12, 2, 0, 5, tzinfo=UTC)
TS = to_db_ts(NOW)
H64 = "a" * 64
H64B = "b" * 64


@dataclass
class Db:
    path: Path
    admin: Engine
    pipeline: Engine
    api: Engine
    readonly: Engine


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Db]:
    path = tmp_path / "posrecon.db"
    init_database(path)
    engines = Db(
        path=path,
        admin=create_db_engine(path, DbRole.ADMIN),
        pipeline=create_db_engine(path, DbRole.PIPELINE),
        api=create_db_engine(path, DbRole.API),
        readonly=create_db_engine(path, DbRole.READONLY),
    )
    with transaction(engines.admin) as conn:
        seed_master(conn)
    yield engines
    for e in (engines.admin, engines.pipeline, engines.api, engines.readonly):
        e.dispose()


def seed_master(conn) -> None:  # type: ignore[no-untyped-def]
    conn.execute(
        text(
            "INSERT INTO ref_store (store_id, store_name, city, region, latitude, longitude, opened_on) "
            "VALUES ('S012', 'Mumbai Store', 'Mumbai', 'West', 19.076, 72.8777, '2026-01-01')"
        )
    )
    for till in ("T01", "T02", "T03", "T04"):
        conn.execute(
            text(
                "INSERT INTO ref_till (store_id, till_id, active_from) VALUES ('S012', :t, '2026-01-01')"
            ),
            {"t": till},
        )


def add_file(conn, sha: str, *, name: str = "POS_S012_T01_20261201_01.psv") -> int:  # type: ignore[no-untyped-def]
    res = conn.execute(
        text(
            "INSERT INTO landing_source_file (sha256, original_name, stored_path, size_bytes, first_received_at) "
            "VALUES (:sha, :n, :p, 10, :ts) RETURNING file_id"
        ),
        {"sha": sha, "n": name, "p": f"archive/{sha}.psv", "ts": TS},
    )
    return int(res.scalar_one())


def line(
    txn_no: int,
    line_no: int = 1,
    *,
    amount: int = 1000,
    h: str = H64,
    src: int = 2,
    till: str = "T01",
) -> dict:
    return {
        "store_id": "S012", "till_id": till, "business_date": "2026-12-01", "txn_no": txn_no,
        "line_no": line_no, "txn_ts": "2026-12-01T10:03:11.000000Z", "txn_type": "SALE", "sku": "SKU00456",
        "qty": 1, "unit_price_paise": amount, "discount_paise": 0, "line_amount_paise": amount,
        "content_hash": h, "source_line_no": src,
    }  # fmt: skip


def scalar(engine: Engine, sql: str, **params: object) -> object:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


@pytest.fixture(scope="session")
def demo_seed_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A small demo seed (6 days, 10 faults) built once per session through the real pipeline (about 2 minutes)."""
    import eval.demo as demo  # local import: only the seed tests need the eval package

    root = tmp_path_factory.mktemp("demo-seed")
    demo.DEMO_DIR = root
    cache = root / "seed.db"
    demo.build_seed(days=6, faults=10, cache=cache)
    return cache
