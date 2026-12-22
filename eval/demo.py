"""``make demo``: seed a SQLite database through the real pipeline (demo profile), serve the real API (and the UI when
``frontend/node_modules`` exists), run a smoke check and print the URLs. Synthetic data only; the database lives in
``data/demo/`` and never touches ``data/posrecon.db``. ``--no-serve`` seeds, smoke-checks and exits (used by CI-style checks)."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import bcrypt
import httpx

from eval.chaos import LATE_SLOTS, WEIGHTS, Chaos
from generator.profiles import PROFILES
from posrecon.clock import SystemClock
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole
from posrecon.ops.commands import pending_commands, run_command

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "data" / "demo"
API_PORT, UI_PORT = 8000, 5173
USER = "demo"
DEFAULT_PASSWORD = "demo123"  # noqa: S105  (local synthetic demo only: the API listens on 127.0.0.1; never reuse this anywhere else)


SEED = 42
APPROVER = "approver"
DEFAULT_APPROVER_PASSWORD = "approver123"  # noqa: S105  (local synthetic demo only)
# Demo seed mix: the accepted weights plus the seed-only CASH_MISMATCH (the chaos baseline keeps WEIGHTS unchanged).
SEED_WEIGHTS = {**WEIGHTS, "CASH_MISMATCH": 10}
# Forced first, so every kind of open case exists: 2 conflicts, 1 truncated day left open, 1 cash mismatch.
REQUIRED = ["CONFLICT", "CONFLICT", "TRUNCATED_CLEAN", "CASH_MISMATCH"]
# The last night is at least 17 days before today, so every late file has arrived by "now".
SEED_END = date(2026, 12, 5)  # fixed last night: the cached seed stays valid on every later day
WINDOW_GAP_DAYS = LATE_SLOTS + 1


def window_end() -> date:
    """Last seeded night: fixed (so the cached seed stays valid), but never later than today minus 17 days."""
    return min(SEED_END, SystemClock().now().date() - timedelta(days=WINDOW_GAP_DAYS))


def build_seed(days: int, faults: int, cache: Path) -> None:
    """Run the real pipeline over ``days`` nights with injected faults and store the database at ``cache``."""
    end = window_end()
    profile = dataclasses.replace(
        PROFILES["demo"], days=days, start_date=end - timedelta(days=days - 1)
    )
    work = Path(tempfile.mkdtemp(prefix="work-", dir=DEMO_DIR))
    chaos = Chaos(profile, SEED, faults, work, weights=SEED_WEIGHTS, required=REQUIRED)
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
    shutil.rmtree(work, ignore_errors=True)


def seed(days: int, faults: int, rebuild: bool) -> tuple[Path, str]:
    """Return (run database path, newest business date). The first build is slow and cached; later runs copy it."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    for stale in DEMO_DIR.iterdir():  # best effort: Windows keeps files of a running demo locked
        if stale.name.startswith("seed-"):
            continue
        try:
            shutil.rmtree(stale) if stale.is_dir() else stale.unlink(missing_ok=True)
        except OSError:
            continue
    end = window_end()
    cache = DEMO_DIR / f"seed-{days}d-{faults}f-{end.isoformat()}-v1.db"
    if rebuild or not cache.exists():
        print(
            f"[demo] building {days} days x 12 stores with {faults} faults through the real pipeline "
            "(first run only; cached afterwards, this can take many minutes) ...",
            flush=True,
        )
        started = time.perf_counter()
        part = cache.with_suffix(".part")
        build_seed(days, faults, part)
        part.replace(cache)
        print(f"[demo] seed built in {round(time.perf_counter() - started)} s", flush=True)
    db = DEMO_DIR / f"posrecon-{int(time.time())}.db"  # unique name: an older file may be locked
    shutil.copy(cache, db)
    return db, end.isoformat()


def command_loop(db: Path, stop: threading.Event) -> None:
    """Stand-in for the Dagster command sensor: run pending release commands so UI releases complete."""
    engine = create_db_engine(db, DbRole.PIPELINE)
    clock = SystemClock()
    while not stop.wait(2.0):
        try:
            for command_id, _kind in pending_commands(engine):
                run_command(engine, clock, command_id, code_version="demo")
        except Exception as exc:
            print(f"[demo] command loop: {type(exc).__name__}", flush=True)
    engine.dispose()


def smoke(base: str, password: str, day: str) -> dict[str, Any]:
    """Log in and load the map, a store-day and the chaos scorecard through the real API."""
    health = httpx.get(f"{base}/healthz", timeout=10)
    token = httpx.post(
        f"{base}/api/v1/auth/login", json={"username": USER, "password": password}, timeout=10
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    stores = httpx.get(f"{base}/api/v1/stores?date={day}", headers=headers, timeout=10).json()[
        "items"
    ]
    detail = httpx.get(
        f"{base}/api/v1/store-days/{stores[0]['store_id']}/{day}", headers=headers, timeout=10
    )
    chaos = httpx.get(f"{base}/api/v1/chaos/latest", headers=headers, timeout=10)
    counts: dict[str, int] = {}
    for s in stores:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    ok = health.status_code == 200 and detail.status_code == 200 and bool(stores)
    return {
        "ok": ok,
        "stores": len(stores),
        "states": counts,
        "chaos_scorecard": chaos.status_code == 200,
    }


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_up(url: str) -> None:
    for _ in range(80):
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise RuntimeError(f"{url} did not come up")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval.demo")
    ap.add_argument("--days", "--nights", dest="days", type=int, default=90)
    ap.add_argument("--faults", type=int, default=None, help="default: two thirds of the days")
    ap.add_argument("--rebuild", action="store_true", help="ignore the cached seed database")
    ap.add_argument(
        "--password",
        default=os.environ.get("DEMO_PASSWORD", DEFAULT_PASSWORD),
        help="password for the demo (viewer) user",
    )
    ap.add_argument(
        "--approver-password",
        default=os.environ.get("DEMO_APPROVER_PASSWORD", DEFAULT_APPROVER_PASSWORD),
        help="password for the approver user",
    )
    ap.add_argument("--no-serve", action="store_true", help="seed, smoke-check and exit")
    args = ap.parse_args(argv)
    busy = [port for port in (API_PORT, UI_PORT) if port_in_use(port)]
    if busy:
        print(
            f"[demo] port(s) {busy} already in use: another demo (or program) is still running.\n"
            "       Stop it first: find it with  Get-NetTCPConnection -LocalPort 8000,5173 -State Listen\n"
            "       then  Stop-Process -Id <OwningProcess> -Force   (or press Ctrl+C in the window that runs it).",
            file=sys.stderr,
        )
        return 2
    faults = args.faults if args.faults is not None else max(len(REQUIRED), args.days * 2 // 3)
    db, day = seed(args.days, faults, args.rebuild)
    password = args.password
    users = json.dumps(
        [
            {
                "username": name,
                "password_hash": bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode(),
                "role": role,
            }
            for name, pw, role in (
                (USER, password, "viewer"),
                (APPROVER, args.approver_password, "approver"),
            )
        ]
    )
    stop = threading.Event()
    threading.Thread(target=command_loop, args=(db, stop), daemon=True).start()
    env = {
        **os.environ,
        "DATABASE_PATH": str(db),
        "JWT_SIGNING_KEY": secrets.token_urlsafe(48),
        "API_USERS": users,
    }
    api = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.api.main:app",
            "--port",
            str(API_PORT),
            "--log-level",
            "warning",
        ],
        env=env,
        cwd=ROOT,
    )
    ui: subprocess.Popen[bytes] | None = None
    try:
        base = f"http://127.0.0.1:{API_PORT}"
        wait_up(f"{base}/healthz")
        result = smoke(base, password, day)
        print(f"[demo] smoke check {'PASSED' if result['ok'] else 'FAILED'}: {result}", flush=True)
        if not result["ok"]:
            return 1
        if not result["chaos_scorecard"]:
            print(
                "[demo] note: no chaos scorecard yet (/chaos/latest is 404); run `make chaos SEED=42` to create one",
                flush=True,
            )
        if args.no_serve:
            return 0
        if (ROOT / "frontend" / "node_modules").exists():
            ui_env = {
                **os.environ,
                "VITE_API_URL": "/api/v1",
                "VITE_USE_MOCKS": "false",
                "E2E_PROXY": base,
            }
            npm = shutil.which("npm") or "npm"
            ui = subprocess.Popen(  # noqa: S603
                [npm, "run", "dev", "--", "--host", "127.0.0.1"], cwd=ROOT / "frontend", env=ui_env
            )
        print(
            f"\n[demo] API  {base}/api/v1  (docs/openapi.json; health {base}/healthz)", flush=True
        )
        print(
            f"[demo] UI   http://127.0.0.1:{UI_PORT}  (newest business date {day}; users: {USER} (viewer) and {APPROVER}; credentials are not printed)"
            if ui
            else "[demo] UI   not started: run `make setup` (npm ci) first, then rerun",
            flush=True,
        )
        print("[demo] Ctrl+C to stop", flush=True)
        api.wait()
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        stop.set()
        for proc in (ui, api):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(main())
