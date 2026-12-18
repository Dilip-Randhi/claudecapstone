"""File discovery, sha256 streaming into the immutable archive, replay detection, file receipt (plan 9.1).

Per file:
1. Stream the bytes into ``archive_dir/<sha256>.psv`` while hashing (temp file, then rename; an existing archive
   file is never overwritten; the name is the digest only, never the received file name).
2. One transaction: if the sha256 is already in ``landing_source_file`` insert a replay receipt and stop (business
   tables untouched); otherwise insert ``source_file`` + receipt, parse, record the outcome and rejected rows and,
   unless REJECTED, merge the valid rows (ADR-009). Any exception rolls the whole file back.
3. Only after the commit is the file removed from the incoming directory, so a crash leaves it to be retried.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import Connection, Engine, text

from posrecon.clock import Clock
from posrecon.db.engine import transaction
from posrecon.db.timeutil import to_db_ts
from posrecon.ingest.model import Eligibility, FileStatus, ParseResult
from posrecon.ingest.parser import parse_file
from posrecon.ingest.validate import MAX_FILE_BYTES, TillLookup
from posrecon.merge.stage import merge_file
from posrecon.ops import alerts, runs
from posrecon.recon.evaluate import ReconConfig, reconcile_affected

log = logging.getLogger(__name__)

CHUNK = 1024 * 1024
_SKIP_SUFFIXES = (".tmp", ".part", ".partial", ".crdownload")

_TILL_SQL = text(
    """
    SELECT t.active_from, t.active_to, s.opened_on, s.closed_on,
           EXISTS (SELECT 1 FROM ref_store_closure c
                   WHERE c.store_id = t.store_id AND c.business_date = :d),
           EXISTS (SELECT 1 FROM ref_till_closure c
                   WHERE c.store_id = t.store_id AND c.till_id = t.till_id AND c.business_date = :d)
    FROM ref_till t JOIN ref_store s ON s.store_id = t.store_id
    WHERE t.store_id = :store AND t.till_id = :till
    """
)


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of ingesting one file."""

    file_id: int
    sha256: str
    original_name: str
    status: str  # RECEIVED / PARSED / PARSED_INCOMPLETE / REJECTED (of the stored source file)
    is_replay: bool
    reject_code: str | None = None
    affected: frozenset[tuple[str, str]] = (
        frozenset()
    )  # (store_id, business_date) with NEW rows/conflicts


@dataclass(slots=True)
class BatchResult:
    run_id: int
    results: list[IngestResult] = field(default_factory=list)

    @property
    def affected(self) -> set[tuple[str, str]]:
        return {sd for r in self.results for sd in r.affected}


def discover_files(incoming_dir: Path) -> list[Path]:
    """Regular files waiting in ``incoming_dir``, in arrival order (mtime, then name). No recursion."""
    if not incoming_dir.is_dir():
        return []
    found = [
        p
        for p in incoming_dir.iterdir()
        if p.is_file()
        and not p.is_symlink()
        and not p.name.startswith(".")
        and not p.name.lower().endswith(_SKIP_SUFFIXES)
    ]
    return sorted(found, key=lambda p: (p.stat().st_mtime_ns, p.name))


def archive_file(src: Path, archive_dir: Path) -> tuple[str, Path, int]:
    """Copy ``src`` into the archive as ``<sha256>.psv`` and return (sha256, archive path, size)."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    tmp = archive_dir / f".incoming-{os.urandom(8).hex()}.tmp"
    digest, size = hashlib.sha256(), 0
    try:
        with src.open("rb") as fin, tmp.open("xb") as fout:
            while chunk := fin.read(CHUNK):
                digest.update(chunk)
                fout.write(chunk)
                size += len(chunk)
            fout.flush()
            os.fsync(fout.fileno())
        sha = digest.hexdigest()
        final = archive_dir / f"{sha}.psv"
        if final.exists():  # identical bytes already archived: keep the original, never overwrite
            tmp.unlink()
        else:
            tmp.chmod(0o444)
            tmp.replace(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return sha, final, size


def db_till_lookup(conn: Connection) -> TillLookup:
    """Reference-data lookup for the parser (same calendar semantics as ``posrecon.db.queries``)."""

    def lookup(store_id: str, till_id: str, business_date: date) -> Eligibility:
        day = business_date.isoformat()
        row = conn.execute(_TILL_SQL, {"store": store_id, "till": till_id, "d": day}).first()
        if row is None:
            return Eligibility.UNKNOWN
        active_from, active_to, opened_on, closed_on, store_closed, till_closed = row
        inactive = (
            day < active_from
            or (active_to is not None and day > active_to)
            or day < opened_on
            or (closed_on is not None and day >= closed_on)
            or bool(store_closed)
            or bool(till_closed)
        )
        return Eligibility.INACTIVE if inactive else Eligibility.OK

    return lookup


def _existing(conn: Connection, sha: str) -> tuple[int, str, str | None] | None:
    row = conn.execute(
        text("SELECT file_id, status, reject_code FROM landing_source_file WHERE sha256 = :s"),
        {"s": sha},
    ).first()
    return None if row is None else (int(row[0]), str(row[1]), row[2])


def _receipt(
    conn: Connection, file_id: int, name: str, now: str, replay: bool, run_id: int
) -> None:
    conn.execute(
        text(
            "INSERT INTO landing_file_receipt (file_id, received_name, received_at, is_replay, run_id) "
            "VALUES (:f, :n, :t, :r, :run)"
        ),
        {"f": file_id, "n": name, "t": now, "r": int(replay), "run": run_id},
    )


def _record_parse(conn: Connection, file_id: int, res: ParseResult, now: str, run_id: int) -> None:
    hdr = res.header
    conn.execute(
        text(
            "UPDATE landing_source_file SET store_id = :store, till_id = :till, business_date = :d, "
            "file_seq = :seq, format_version = :ver, status = :status, has_valid_trailer = :trailer, "
            "record_rows = :rows, malformed_rows = :bad, reject_code = :code, reject_detail = :detail, "
            "parsed_at = :now, parsed_run_id = :run WHERE file_id = :f"
        ),
        {
            "store": hdr.store_id if hdr else None,
            "till": hdr.till_id if hdr else None,
            "d": hdr.business_date.isoformat() if hdr else None,
            "seq": hdr.file_seq if hdr else None,
            "ver": hdr.format_version if hdr else None,
            "status": res.status.value,
            "trailer": None if res.status is FileStatus.REJECTED else int(res.has_valid_trailer),
            "rows": res.record_rows,
            "bad": res.malformed_rows,
            "code": res.reject_code,
            "detail": res.reject_detail,
            "now": now,
            "run": run_id,
            "f": file_id,
        },
    )
    if res.rejected_rows:
        conn.execute(
            text(
                "INSERT INTO landing_rejected_row (file_id, source_line_no, error_code, raw_excerpt) "
                "VALUES (:f, :n, :c, :x)"
            ),
            [
                {"f": file_id, "n": r.source_line_no, "c": r.code, "x": r.excerpt}
                for r in res.rejected_rows
            ],
        )


def ingest_file(
    engine: Engine, path: Path, *, clock: Clock, run_id: int, archive_dir: Path
) -> IngestResult:
    """Ingest one file in one transaction (see module docstring) and remove it from incoming."""
    sha, archived, size = archive_file(path, archive_dir)
    name = path.name
    with transaction(engine) as conn:
        now = clock.now()
        stamp = to_db_ts(now)
        known = _existing(conn, sha)
        if known is not None:  # layer 1 idempotency: same bytes, any name -> receipt only
            _receipt(conn, known[0], name, stamp, True, run_id)
            result = IngestResult(known[0], sha, name, known[1], True, known[2])
        else:
            file_id = int(
                conn.execute(
                    text(
                        "INSERT INTO landing_source_file (sha256, original_name, stored_path, size_bytes, "
                        "first_received_at) VALUES (:sha, :n, :p, :size, :t) RETURNING file_id"
                    ),
                    {"sha": sha, "n": name, "p": str(archived), "size": size, "t": stamp},
                ).scalar_one()
            )
            _receipt(conn, file_id, name, stamp, False, run_id)
            oversize = size > MAX_FILE_BYTES
            res = parse_file(
                b"" if oversize else archived.read_bytes(),
                file_name=name,
                now=now,
                lookup=db_till_lookup(conn),
                size_bytes=size,
            )
            _record_parse(conn, file_id, res, stamp, run_id)
            if (
                res.status is FileStatus.REJECTED
            ):  # T17: one alert per rejected file (dedupe: sha256)
                alerts.raise_alert(
                    conn,
                    clock,
                    alerts.file_rejected(file_id, sha, name, res.reject_code),
                    alerts.default_sink(),
                )
            affected = (
                set()
                if res.status is FileStatus.REJECTED
                else merge_file(conn, res, file_id, run_id, now)
            )
            result = IngestResult(
                file_id, sha, name, res.status.value, False, res.reject_code, frozenset(affected)
            )
    try:
        path.unlink()
    except OSError:  # committed already; a leftover file is a harmless replay next run
        log.warning("could not remove %s from incoming after ingest", name)
    return result


def ingest_incoming(
    engine: Engine,
    incoming_dir: Path,
    archive_dir: Path,
    clock: Clock,
    *,
    code_version: str,
    mode: str = "INCREMENTAL",
    params: Mapping[str, object] | None = None,
    reconcile: bool = True,
    recon_config: ReconConfig | None = None,
) -> BatchResult:
    """Run one recorded ingest over every file in ``incoming_dir`` (one transaction per file).

    After the files are merged, every affected store-day is reconciled (rules, state machine, quarantine) once,
    each in its own transaction (T10/T11). ``reconcile=False`` ingests only (backfill REINGEST, tests).
    """
    files = discover_files(incoming_dir)
    run_id = runs.start_run(engine, clock, mode=mode, code_version=code_version, params=params)
    batch = BatchResult(run_id)
    try:
        for path in files:
            batch.results.append(
                ingest_file(engine, path, clock=clock, run_id=run_id, archive_dir=archive_dir)
            )
    except BaseException as exc:
        runs.fail_run(engine, clock, run_id, f"{type(exc).__name__}: {exc}")
        raise
    rs = batch.results
    counters = {
        "files_seen": len(rs),
        "files_new": sum(not r.is_replay for r in rs),
        "files_replayed": sum(r.is_replay for r in rs),
        "files_rejected": sum(r.status == "REJECTED" and not r.is_replay for r in rs),
    }
    if reconcile:
        try:
            summary = reconcile_affected(
                engine, clock, batch.affected, run_id=run_id, config=recon_config
            )
        except BaseException as exc:
            runs.fail_run(engine, clock, run_id, f"{type(exc).__name__}: {exc}")
            raise
        counters["store_days_evaluated"] = summary.evaluated
        counters["store_days_quarantined"] = summary.quarantined
    runs.finish_run(engine, clock, run_id, counters)
    alerts.flush_default()  # webhook only after everything committed
    return batch
