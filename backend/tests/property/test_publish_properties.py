"""T12 properties: hash order independence; after ANY sequence of deliveries I1-I6 hold, recomputation changes
nothing, and the end state equals the order-independent result (Hypothesis on real SQLite files)."""

from __future__ import annotations

import itertools
from datetime import date
from functools import cache

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from generator.catalogue import build_prices
from generator.format import file_name, render_records
from generator.simulate import compute_totals, simulate_till_day
from posrecon.db.engine import create_db_engine, transaction
from posrecon.db.init import init_database
from posrecon.db.roles import DbRole
from posrecon.ops import runs
from posrecon.ops.invariants import check_all
from posrecon.publish.publish import Figures, figures_hash
from posrecon.recon.codes import StoreDayStatus
from posrecon.recon.evaluate import evaluate_store_day
from tests.integration.conftest import Db, seed_master
from tests.integration.ingest_helpers import World, join

PRICES = build_prices(7)
TILLS = ("T01", "T02", "T03", "T04")
FIELDS = list(Figures.__dataclass_fields__)


@given(
    values=st.lists(st.integers(0, 10**12), min_size=len(FIELDS), max_size=len(FIELDS)),
    status=st.sampled_from([StoreDayStatus.PROVISIONAL, StoreDayStatus.FINAL]),
    expected=st.integers(0, 40),
    reported=st.integers(0, 40),
    seed=st.randoms(),
)
def test_figures_hash_does_not_depend_on_field_order(
    values: list[int], status: StoreDayStatus, expected: int, reported: int, seed: object
) -> None:
    figures = Figures(**dict(zip(FIELDS, values, strict=True)))
    h = figures_hash(figures, status, expected, reported)
    shuffled = dict(figures.as_dict())
    items = list(shuffled.items())
    seed.shuffle(items)  # type: ignore[attr-defined]
    assert figures_hash(Figures(**dict(items)), status, expected, reported) == h


@cache
def _till(till: str) -> tuple[str, str, int]:
    td = simulate_till_day(7, "S012", till, date(2026, 12, 1), False, PRICES)
    totals = compute_totals(td)
    return file_name(td), join(render_records(td, totals)), totals.net


@pytest.fixture(scope="module")
def counter() -> itertools.count:  # type: ignore[type-arg]
    return itertools.count()


@pytest.fixture(scope="module")
def db_factory(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    """Builds a fresh migrated database (four roles, seeded master data) per Hypothesis example."""
    made: list[Db] = []

    def make(i: int) -> Db:
        path = tmp_path_factory.mktemp(f"example{i}") / "posrecon.db"
        init_database(path)
        db = Db(
            path=path,
            admin=create_db_engine(path, DbRole.ADMIN),
            pipeline=create_db_engine(path, DbRole.PIPELINE),
            api=create_db_engine(path, DbRole.API),
            readonly=create_db_engine(path, DbRole.READONLY),
        )
        with transaction(db.admin) as conn:
            seed_master(conn)
        made.append(db)
        return db

    yield make
    for db in made:
        for engine in (db.admin, db.pipeline, db.api, db.readonly):
            engine.dispose()


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    batches=st.lists(
        st.lists(st.sampled_from(TILLS), min_size=1, max_size=4, unique=True),
        min_size=1,
        max_size=4,
    )
)
def test_invariants_hold_after_random_delivery_sequences(
    batches: list[list[str]],
    db_factory,
    counter,  # type: ignore[no-untyped-def]
) -> None:
    db: Db = db_factory(next(counter))
    world = World(db, db.path.parent)
    delivered: set[str] = set()
    for batch in batches:
        for t in batch:  # re-delivering a till (replay, same name) is allowed
            name, content, _ = _till(t)
            world.drop(name, content)
            delivered.add(t)
        world.ingest()
        with db.pipeline.connect() as conn:
            assert [str(v) for v in check_all(conn)] == []
    versions = world.count("publish_store_day_sales")
    assert 1 <= versions <= len(batches)  # at most one version per delivery batch
    net = sum(_till(t)[2] for t in delivered)
    cur = world.fingerprint()
    run_id = runs.start_run(db.pipeline, world.clock, mode="FINALISE", code_version="t")
    out = evaluate_store_day(db.pipeline, world.clock, "S012", "2026-12-01", run_id=run_id)
    assert out.publication is not None and out.publication.published is False
    assert world.fingerprint() == cur  # recompute is a no-op
    with db.pipeline.connect() as conn:
        (got,) = conn.exec_driver_sql(
            "SELECT net_sales_paise FROM publish_store_day_sales WHERE superseded_at IS NULL"
        ).one()
    assert got == net  # end state equals the order-independent total of what was delivered
