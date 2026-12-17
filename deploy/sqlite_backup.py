"""SQLite backup / verify / restore helper used by deploy/backup.sh and deploy/restore.sh (stdlib only).

Runs on the host (BACKUP_MODE=local) or is piped into the pipeline container
(``docker compose exec -T pipeline python - backup ...``), so the same code is tested locally and used on the VM.

* backup: online consistent copy through ``sqlite3.Connection.backup`` (safe while the pipeline writes in WAL
  mode; never a raw file copy), ``PRAGMA integrity_check`` on the copy, then retention.
* verify: integrity_check of a backup file.
* restore: verify, keep the current file as ``<db>.pre-restore-<ts>``, replace it atomically and delete the
  stale ``-wal`` / ``-shm`` files.
Deploy tooling, not part of ``src/posrecon``; it never touches business data.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path


def _out(msg: str) -> None:
    sys.stdout.write(msg + "\n")


def _err(msg: str) -> None:
    sys.stderr.write(msg + "\n")


PREFIX = "posrecon-"
SUFFIX = ".db"


def _stamp() -> str:
    return os.environ.get("BACKUP_STAMP") or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def integrity_ok(path: Path) -> bool:
    """True when the file opens read-only and ``PRAGMA integrity_check`` returns ``ok``."""
    uri = f"file:{path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.DatabaseError:
        return False
    finally:
        conn.close()
    return rows == [("ok",)]


def prune(dest: Path, keep: int) -> list[Path]:
    """Delete all but the newest ``keep`` backups (names sort chronologically)."""
    files = sorted(p for p in dest.glob(f"{PREFIX}*{SUFFIX}") if p.is_file())
    doomed = files[: max(0, len(files) - keep)]
    for p in doomed:
        p.unlink()
    return doomed


def cmd_backup(args: argparse.Namespace) -> int:
    db = Path(args.db)
    dest = Path(args.dest)
    if not db.is_file():
        _err(f"ERROR: database not found: {db}")
        return 1
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"{PREFIX}{_stamp()}{SUFFIX}"
    src = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=30)
    out = sqlite3.connect(target.as_posix())
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    if not integrity_ok(target):
        target.unlink(missing_ok=True)
        _err(f"ERROR: integrity_check failed for {target.name}; backup removed")
        return 1
    removed = prune(dest, args.keep)
    _out(f"BACKUP_OK {target.as_posix()} bytes={target.stat().st_size} pruned={len(removed)}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        _err(f"ERROR: not a file: {path}")
        return 1
    if not integrity_ok(path):
        _err(f"ERROR: integrity_check failed: {path}")
        return 1
    _out(f"VERIFY_OK {path.as_posix()}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    db = Path(args.db)
    src = Path(args.source)
    if cmd_verify(argparse.Namespace(file=src.as_posix())) != 0:
        return 1
    if db.exists():
        shutil.copy2(db, db.with_name(f"{db.name}.pre-restore-{_stamp()}"))
    tmp = db.with_name(f"{db.name}.restore-tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, db)
    for suffix in ("-wal", "-shm"):
        Path(f"{db.as_posix()}{suffix}").unlink(missing_ok=True)
    if not integrity_ok(db):
        _err("ERROR: restored database failed integrity_check")
        return 1
    _out(f"RESTORE_OK {db.as_posix()} from {src.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--db", required=True)
    b.add_argument("--dest", required=True)
    b.add_argument("--keep", type=int, default=14)
    b.set_defaults(func=cmd_backup)
    v = sub.add_parser("verify")
    v.add_argument("file")
    v.set_defaults(func=cmd_verify)
    r = sub.add_parser("restore")
    r.add_argument("--db", required=True)
    r.add_argument("--from", dest="source", required=True)
    r.set_defaults(func=cmd_restore)
    args = parser.parse_args(argv)
    if args.cmd == "backup" and args.keep < 1:
        parser.error("--keep must be >= 1")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
