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
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import bcrypt
import httpx

from eval.chaos import Chaos
from eval.load import freshness
from generator.profiles import PROFILES

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "data" / "demo"
API_PORT, UI_PORT = 8000, 5173
USER = "demo"
DEFAULT_PASSWORD = "demo123"  # noqa: S105  (local synthetic demo only: the API listens on 127.0.0.1; never reuse this anywhere else)


def seed(nights: int) -> tuple[Path, str]:
    """Generate and ingest ``nights`` simulated nights of the demo profile; return (db path, newest business date)."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    for (
        stale
    ) in DEMO_DIR.iterdir():  # best effort: Windows keeps files of a still-running demo locked
        try:
            shutil.rmtree(stale) if stale.is_dir() else stale.unlink(missing_ok=True)
        except OSError:
            continue
    work = Path(tempfile.mkdtemp(prefix="work-", dir=DEMO_DIR))
    chaos = Chaos(dataclasses.replace(PROFILES["demo"], days=nights), 42, 0, work)
    try:
        chaos.base_skip = set()
        chaos.seed_master()
        chaos.generate()
        chaos.schedule_base()
        fresh = freshness(chaos, nights)
        day = (chaos.profile.start_date + timedelta(days=nights - 1)).isoformat()
    finally:
        chaos.close()
    db = (
        DEMO_DIR / f"posrecon-{int(time.time())}.db"
    )  # unique name: an older file may still be locked
    shutil.copy(work / "posrecon.db", db)
    shutil.rmtree(work, ignore_errors=True)
    print(
        f"[demo] seeded {nights} nights; newest night {fresh['files_timed']} files in {fresh['batch_seconds']} s",
        flush=True,
    )
    return db, day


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
    ap.add_argument("--nights", type=int, default=2)
    ap.add_argument(
        "--password",
        default=os.environ.get("DEMO_PASSWORD", DEFAULT_PASSWORD),
        help="password for the demo user",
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
    db, day = seed(args.nights)
    password = args.password
    users = json.dumps(
        [
            {
                "username": USER,
                "password_hash": bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode(),
                "role": "viewer",
            }
        ]
    )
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
            f"[demo] UI   http://127.0.0.1:{UI_PORT}  (newest business date {day}; sign in with the demo user, credentials are not printed)"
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
        for proc in (ui, api):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(main())
