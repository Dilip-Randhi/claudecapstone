"""Helpers shared by the ingest / merge integration tests (T07, T08)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from posrecon.clock import ManualClock
from posrecon.ingest.crc import seal
from posrecon.ingest.registry import BatchResult, ingest_incoming
from posrecon.ops.fingerprint import db_fingerprint
from tests.integration.conftest import Db

FIXTURE = (
    Path(__file__).parents[3] / "generator" / "tests" / "fixtures" / "POS_S012_T03_20261201_01.psv"
)
NAME = FIXTURE.name
NOW = datetime(2026, 12, 2, 0, 5, tzinfo=UTC)
CORE_TABLES = ("core_txn_line", "core_txn_payment", "core_till_trailer", "core_key_conflict")


class World:
    """An incoming dir, an archive dir, a manual clock and an engine, with convenience methods."""

    def __init__(self, db: Db, root: Path) -> None:
        self.db = db
        self.incoming = root / "incoming"
        self.archive = root / "archive"
        self.incoming.mkdir()
        self.clock = ManualClock(NOW)

    def drop(self, name: str, content: str | bytes) -> Path:
        path = self.incoming / name
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        return path

    def ingest(self) -> BatchResult:
        self.clock.advance(timedelta(seconds=1))
        return ingest_incoming(
            self.db.pipeline, self.incoming, self.archive, self.clock, code_version="test"
        )

    def ingest_one(self, name: str, content: str | bytes):  # type: ignore[no-untyped-def]
        self.drop(name, content)
        batch = self.ingest()
        assert len(batch.results) == 1
        return batch.results[0]

    def fingerprint(self) -> str:
        return db_fingerprint(self.db.pipeline)

    def count(self, table: str) -> int:
        with self.db.pipeline.connect() as conn:
            return int(conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())

    def counts(self) -> dict[str, int]:
        return {t: self.count(t) for t in CORE_TABLES}


def fixture_lines() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").splitlines()


def join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def reseal(line: str, **changes: str) -> str:
    """Re-seal a fixture record after replacing fields by index: reseal(line, **{"7": "100"})."""
    f = line.rsplit("|", 1)[0].split("|")
    for idx, value in changes.items():
        f[int(idx)] = value
    return seal(f)


def header(
    seq: str = "01", generated: str = "2026-12-02T00:12:09+05:30", pos: str = "POSX-4.2"
) -> str:
    return seal(["H", "1.0", "S012", "T03", "2026-12-01", seq, generated, pos])
