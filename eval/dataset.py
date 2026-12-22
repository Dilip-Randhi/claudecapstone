"""Synthetic dataset manager (ADR-017): generate, reuse, list and select datasets. No serving here.

A dataset is the real pipeline (ingest, merge, reconcile, publish) run over synthetic till files with injected faults
(late, duplicate, truncated, conflicting, cash-mismatch files). Each one lives in ``data/datasets/<key>/`` as
``dataset.db`` (the pristine snapshot, never modified after the build), ``files/`` (every ingested till file as
``<sha256>.psv``) and ``manifest.json``. The key is
``<profile>-<days>d-<faults>f-seed<seed>-<last night>``. An existing dataset is reused and never overwritten unless
``--rebuild`` is given. CLI: ``python -m eval.dataset generate|regenerate|list|use``.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from eval.chaos import LATE_SLOTS, WEIGHTS, Chaos
from generator.profiles import PROFILES
from posrecon.clock import SystemClock

ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = ROOT / "data" / "datasets"
ACTIVE_FILE = "active.json"
DEFAULT_PROFILE = "standard"
DEFAULT_DAYS = 90
DEFAULT_SEED = 42
SEED = DEFAULT_SEED
# Dataset fault mix: the accepted chaos weights plus CASH_MISMATCH (the chaos baseline keeps WEIGHTS unchanged).
SEED_WEIGHTS = {**WEIGHTS, "CASH_MISMATCH": 10}
# Forced first, so every kind of open case exists: 2 conflicts, 1 truncated day left open, 1 cash mismatch.
REQUIRED = ["CONFLICT", "CONFLICT", "TRUNCATED_CLEAN", "CASH_MISMATCH"]
# Fixed last night, so a cached dataset stays valid on every later day.
SEED_END = date(2026, 12, 5)
WINDOW_GAP_DAYS = LATE_SLOTS + 1  # every late file has arrived by "now"
FORMAT_VERSION = 1


def log(message: str) -> None:
    print(f"[dataset] {message}", flush=True)


def default_faults(days: int) -> int:
    return max(len(REQUIRED), days * 2 // 3)


def window_end() -> date:
    """Last generated night: fixed (so a cached dataset stays valid), never later than today minus 17 days."""
    return min(SEED_END, SystemClock().now().date() - timedelta(days=WINDOW_GAP_DAYS))


def dataset_key(profile: str, days: int, faults: int, seed: int) -> str:
    return f"{profile}-{days}d-{faults}f-seed{seed}-{window_end().isoformat()}"


def dataset_path(key: str) -> Path:
    return DATASET_DIR / key


def build_seed(
    days: int,
    faults: int,
    cache: Path,
    profile: str = DEFAULT_PROFILE,
    seed: int = SEED,
    archive_to: Path | None = None,
) -> None:
    """Run the real pipeline over ``days`` nights with injected faults and store the database at ``cache``."""
    end = window_end()
    prof = dataclasses.replace(
        PROFILES[profile], days=days, start_date=end - timedelta(days=days - 1)
    )
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="work-", dir=DATASET_DIR))
    chaos = Chaos(prof, seed, faults, work, weights=SEED_WEIGHTS, required=REQUIRED)
    try:
        chaos.base_skip = set()
        chaos.seed_master()
        chaos.generate()
        chaos.plan()
        chaos.schedule_base()
        chaos.deliver_all(days - 1 + LATE_SLOTS)
    finally:
        chaos.close()
    shutil.copy(work / "posrecon.db", cache)
    if (
        archive_to is not None and (work / "archive").exists()
    ):  # keep the raw till files (<sha256>.psv)
        shutil.copytree(work / "archive", archive_to, dirs_exist_ok=True)
    for _ in range(5):  # Windows may hold a file lock for a moment after the engine closes
        shutil.rmtree(work, ignore_errors=True)
        if not work.exists():
            break
        time.sleep(1)


def _summarise(db: Path) -> dict[str, Any]:
    """Counts read back from the finished database (never typed by hand)."""
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:

        def one(sql: str) -> Any:
            return conn.execute(sql).fetchone()[0]

        states = dict(
            conn.execute(
                "SELECT status, count(*) FROM recon_store_day_state GROUP BY status"
            ).fetchall()
        )
        return {
            "stores": one("SELECT count(*) FROM ref_store"),
            "tills": one("SELECT count(*) FROM ref_till"),
            "files": one("SELECT count(*) FROM landing_source_file"),
            "replay_receipts": one("SELECT count(*) FROM landing_file_receipt"),
            "line_rows": one("SELECT count(*) FROM core_txn_line"),
            "key_conflicts": one("SELECT count(*) FROM core_key_conflict"),
            "store_day_states": states,
            "first_date": one("SELECT min(business_date) FROM recon_store_day_state"),
            "last_date": one("SELECT max(business_date) FROM recon_store_day_state"),
        }
    finally:
        conn.close()
        for suffix in ("-wal", "-shm"):  # a read-only open can leave empty WAL sidecars behind
            Path(str(db) + suffix).unlink(missing_ok=True)


def ensure_dataset(
    days: int = DEFAULT_DAYS,
    faults: int | None = None,
    *,
    profile: str = DEFAULT_PROFILE,
    seed: int = SEED,
    rebuild: bool = False,
) -> Path:
    """Return the dataset directory, building it only when missing (or when ``rebuild`` is set)."""
    faults = default_faults(days) if faults is None else faults
    key = dataset_key(profile, days, faults, seed)
    folder = dataset_path(key)
    db = folder / "dataset.db"
    if db.exists() and not rebuild:
        log(f"reusing existing dataset {key}")
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    log(
        f"building {key}: {days} nights, {faults} injected faults, through the real pipeline "
        "(first build only, cached afterwards; this can take many minutes)"
    )
    started = time.perf_counter()
    part = folder / "dataset.db.part"
    build_seed(days, faults, part, profile, seed, archive_to=folder / "files")
    part.replace(db)
    if rebuild:  # a rebuilt dataset invalidates the working copy served from the old one
        (folder / "working.db").unlink(missing_ok=True)
    seconds = round(time.perf_counter() - started)
    manifest = {
        "format": FORMAT_VERSION,
        "key": key,
        "profile": profile,
        "days": days,
        "faults": faults,
        "seed": seed,
        "last_night": window_end().isoformat(),
        "built_at": SystemClock().now().isoformat(),
        "build_seconds": seconds,
        "contents": _summarise(db),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"dataset built in {seconds} s")
    return folder


def working_db(folder: Path, *, reset: bool = False) -> Path:
    """The database the application serves: a persistent copy, so releases and backfills survive restarts."""
    work = folder / "working.db"
    if reset or not work.exists():
        for suffix in ("", "-wal", "-shm"):
            Path(str(work) + suffix).unlink(missing_ok=True)
        shutil.copy(folder / "dataset.db", work)
    return work


def list_datasets() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    active = get_active()
    if DATASET_DIR.exists():
        for folder in sorted(DATASET_DIR.iterdir()):
            manifest = folder / "manifest.json"
            if folder.is_dir() and manifest.exists() and (folder / "dataset.db").exists():
                info = json.loads(manifest.read_text(encoding="utf-8"))
                info["active"] = folder.name == active
                out.append(info)
    return out


def get_active() -> str | None:
    pointer = DATASET_DIR / ACTIVE_FILE
    if pointer.exists():
        return json.loads(pointer.read_text(encoding="utf-8")).get("key")
    return None


def set_active(key: str) -> None:
    if not (dataset_path(key) / "dataset.db").exists():
        raise SystemExit(f"unknown dataset '{key}' (see: python -m eval.dataset list)")
    (DATASET_DIR / ACTIVE_FILE).write_text(json.dumps({"key": key}), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval.dataset", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (
        ("generate", "build a dataset if it does not exist yet (never overwrites)"),
        ("regenerate", "rebuild a dataset even if it exists (replaces it and its working copy)"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--days", "--nights", dest="days", type=int, default=DEFAULT_DAYS)
        p.add_argument("--faults", type=int, default=None, help="default: two thirds of the days")
        p.add_argument("--seed", type=int, default=DEFAULT_SEED)
        p.add_argument("--profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE)
        p.add_argument("--use", action="store_true", help="make it the active dataset")
    sub.add_parser("list", help="list generated datasets")
    use = sub.add_parser("use", help="select the dataset served by run.py")
    use.add_argument("key")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        for info in list_datasets():
            c = info["contents"]
            mark = "*" if info["active"] else " "
            print(
                f"{mark} {info['key']}  files={c['files']} stores={c['stores']} "
                f"{c['first_date']}..{c['last_date']}"
            )
        return 0
    if args.cmd == "use":
        set_active(args.key)
        return 0
    folder = ensure_dataset(
        args.days,
        args.faults,
        profile=args.profile,
        seed=args.seed,
        rebuild=args.cmd == "regenerate",
    )
    if args.use:
        set_active(folder.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
