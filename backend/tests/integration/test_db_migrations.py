"""T03: migration 0001 from an empty database, up/down/up, and fidelity to plan Appendix A."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from posrecon.db.engine import create_db_engine, journal_mode
from posrecon.db.init import REPO_ROOT, downgrade_database, init_database
from posrecon.db.roles import DbRole

pytestmark = pytest.mark.integration

PG_REFERENCE = REPO_ROOT / "docs" / "reference" / "schema.sql"
RENAMED_COLUMNS = {"cost_usd": "cost_micro_usd"}  # money stored as integer micro-USD (no floats)


def pg_tables_and_columns() -> tuple[dict[str, list[str]], set[str]]:
    """Tables (schema_table -> columns) and views parsed from the original PostgreSQL DDL."""
    ddl = PG_REFERENCE.read_text(encoding="utf-8")
    tables: dict[str, list[str]] = {}
    for m in re.finditer(
        r"CREATE TABLE (\w+)\.(\w+) \((.*?)\n\)( PARTITION BY [^;]*)?;", ddl, re.S
    ):
        schema, name, body = m.group(1), m.group(2), m.group(3)
        if re.search(r"_\d{4}_\d{2}$|_default$", name):
            continue  # partitions have no SQLite equivalent
        cols = []
        for raw in body.splitlines():
            ln = raw.strip()
            if (
                not raw.startswith("    ")
                or raw.startswith("     ")
                or ln.startswith(("--", "PRIMARY", "CHECK", "UNIQUE", "FOREIGN"))
            ):
                continue
            first = ln.split()[0].rstrip(",")
            if first == "LIKE":
                continue
            if re.fullmatch(r"[a-z_0-9]+", first):
                cols.append(first)
        tables[f"{schema}_{name}"] = cols
    views = {f"{s}_{n}" for s, n in re.findall(r"CREATE VIEW (\w+)\.(\w+)", ddl)}
    return tables, views


def sqlite_objects(path: Path) -> dict[str, list[str]]:
    engine = create_db_engine(path, DbRole.READONLY)
    try:
        with engine.connect() as conn:
            names = [
                r[0]
                for r in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
                )
            ]
            return {
                n: [c[1] for c in conn.exec_driver_sql(f"PRAGMA table_xinfo({n})")] for n in names
            }
    finally:
        engine.dispose()


def test_migrate_from_empty_database_creates_every_appendix_a_table(tmp_path: Path) -> None:
    path = tmp_path / "fresh.db"
    assert not path.exists()
    init_database(path)
    objs = sqlite_objects(path)
    pg_tables, pg_views = pg_tables_and_columns()
    assert len(pg_tables) == 26  # tables in Appendix A excluding partitions
    missing = set(pg_tables) - set(objs)
    assert not missing, f"Appendix A tables missing in SQLite: {sorted(missing)}"
    engine = create_db_engine(path, DbRole.READONLY)
    with engine.connect() as conn:
        views = {
            r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='view'")
        }
        version = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
    engine.dispose()
    assert views == pg_views
    assert version == "0001"


def test_every_appendix_a_column_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "cols.db"
    init_database(path)
    objs = sqlite_objects(path)
    pg_tables, _ = pg_tables_and_columns()
    for table, cols in pg_tables.items():
        expected = [RENAMED_COLUMNS.get(c, c) for c in cols]
        actual = objs[table]
        absent = [c for c in expected if c not in actual]
        assert not absent, f"{table}: columns missing {absent}"
    # LIKE core.txn_line (history) must carry every txn_line column plus the three supersede columns
    assert set(objs["core_txn_line"]) - {"loaded_at"} <= set(objs["core_txn_line_history"])
    assert {"superseded_at", "superseded_by_file", "superseded_case_id"} <= set(
        objs["core_txn_line_history"]
    )


def test_database_uses_wal_and_foreign_keys(tmp_path: Path) -> None:
    path = tmp_path / "wal.db"
    init_database(path)
    for role in (DbRole.PIPELINE, DbRole.API, DbRole.READONLY, DbRole.ADMIN):
        engine = create_db_engine(path, role)
        with engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1, role
            assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 5000, role
        assert journal_mode(engine) == "wal", role
        engine.dispose()


def test_up_down_up_is_clean_and_repeatable(tmp_path: Path) -> None:
    path = tmp_path / "updown.db"
    init_database(path)
    downgrade_database(path)
    assert set(sqlite_objects(path)) - {"sqlite_sequence"} == {"alembic_version"}
    init_database(path)
    assert "core_txn_line" in sqlite_objects(path)
    init_database(path)  # already at head: no-op, no error


def test_failed_migration_leaves_no_partial_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DDL is transactional on SQLite: a statement failing mid-migration rolls the whole revision back."""
    import importlib.util

    path = tmp_path / "broken.db"
    spec = importlib.util.spec_from_file_location(
        "m0001", REPO_ROOT / "db/migrations/versions/0001_initial_schema.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    stmts = mod.statements()
    sql = (REPO_ROOT / "db/migrations/sql/0001_initial_schema.sql").read_text(encoding="utf-8")
    assert len(stmts) == len(
        re.findall(r"^CREATE ", sql, re.M)
    )  # every statement was split out exactly once
    engine = create_db_engine(path, DbRole.ADMIN)
    try:
        with (
            pytest.raises(Exception, match=r"incomplete input|syntax error"),
            engine.begin() as conn,
        ):
            for s in stmts[:10]:
                conn.exec_driver_sql(s)
            conn.exec_driver_sql("CREATE TABLE oops (")
        with engine.connect() as conn:
            assert (
                conn.exec_driver_sql(
                    "SELECT count(*) FROM sqlite_master WHERE type='table'"
                ).scalar_one()
                == 0
            )
    finally:
        engine.dispose()


def test_alembic_cli_runs_with_database_path_from_environment(tmp_path: Path) -> None:
    path = tmp_path / "cli.db"
    env = {
        "DATABASE_PATH": str(path),
        "PATH": str(Path(sys.executable).parent),
        "SYSTEMROOT": "C:\\Windows",
    }
    r = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini"), "upgrade", "head"],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    engine = create_db_engine(path, DbRole.READONLY)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001"
    engine.dispose()


def test_migration_passes_expand_only_lint() -> None:
    r = subprocess.run(  # noqa: S603
        [sys.executable, str(REPO_ROOT / "scripts/check_migration_expand_only.py")],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr


def test_money_columns_are_integers_not_floats(tmp_path: Path) -> None:
    path = tmp_path / "money.db"
    init_database(path)
    engine = create_db_engine(path, DbRole.READONLY)
    with engine.connect() as conn:
        for table in sqlite_objects(path):
            for col in conn.exec_driver_sql(f"PRAGMA table_info({table})"):
                if col[1].endswith("_paise") or col[1].endswith("micro_usd"):
                    assert col[2].upper() == "INTEGER", f"{table}.{col[1]} is {col[2]}"
    engine.dispose()
