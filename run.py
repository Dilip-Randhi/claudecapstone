"""Single startup command: ``python run.py``.

Orchestrates, as separate components: (1) environment, (2) synthetic dataset (``eval.dataset``: reused when it already
exists, built when missing), (3) the Flask API (``python -m backend.api``), (4) the React frontend (Vite). Ctrl+C stops
what this launcher started. Data generation also works on its own: ``python -m eval.dataset generate|regenerate|list|use``.

Examples:
    python run.py                         # active dataset, or the default 90 nights
    python run.py --days 30 --faults 20   # another dataset (the others are kept)
    python run.py --rebuild               # regenerate the selected dataset
    python run.py --reset-data            # discard releases/backfills done in the UI, start from the snapshot
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import bcrypt
import httpx

from eval import dataset
from posrecon.clock import SystemClock
from posrecon.db.engine import create_db_engine
from posrecon.db.roles import DbRole
from posrecon.ops.commands import pending_commands, run_command

ROOT = Path(__file__).resolve().parent
# Local development defaults only (API listens on 127.0.0.1). Override with the environment variables below.
# One local account with full access (dashboards, quarantine release, backfills). Override the password with APP_PASSWORD.
LOCAL_USER = "admin"
LOCAL_PASSWORD_ENV, LOCAL_PASSWORD_DEFAULT = "APP_PASSWORD", "admin123"


def log(message: str) -> None:
    print(f"[run] {message}", flush=True)  # noqa: T201


def load_env() -> None:
    """Load the local environment file (never printed). Real environment variables win."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv is optional; plain environment variables still work
        return
    load_dotenv(ROOT / ".env", override=False)


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_up(url: str, proc: subprocess.Popen[bytes] | None = None, tries: int = 120) -> None:
    for _ in range(tries):
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"process exited early ({proc.returncode}) while waiting for {url}")
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise RuntimeError(f"{url} did not come up")


def command_loop(db: Path, stop: threading.Event) -> None:
    """Stand-in for the Dagster command sensor: runs pending release/backfill commands queued from the UI."""
    engine = create_db_engine(db, DbRole.PIPELINE)
    clock = SystemClock()
    while not stop.wait(2.0):
        try:
            for command_id, _kind in pending_commands(engine):
                run_command(engine, clock, command_id, code_version="local")
        except Exception as exc:
            log(f"command loop: {type(exc).__name__}")
    engine.dispose()


def signing_key() -> str:
    """A signing key kept across restarts (data/runtime), so a backend restart does not end browser sessions."""
    path = ROOT / "data" / "runtime" / "jwt.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def build_users() -> tuple[str, dict[str, str]]:
    password = os.environ.get(LOCAL_PASSWORD_ENV, LOCAL_PASSWORD_DEFAULT)
    user = {
        "username": LOCAL_USER,
        "password_hash": bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode(),
        "role": "admin",
    }
    return json.dumps([user]), {LOCAL_USER: password}


def smoke(base: str, password: str, day: str) -> dict[str, Any]:
    """Log in and load the store list and one store-day through the real API."""
    health = httpx.get(f"{base}/healthz", timeout=10)
    token = httpx.post(
        f"{base}/api/v1/auth/login", json={"username": LOCAL_USER, "password": password}, timeout=10
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    stores = httpx.get(f"{base}/api/v1/stores?date={day}", headers=headers, timeout=10).json()[
        "items"
    ]
    detail = httpx.get(
        f"{base}/api/v1/store-days/{stores[0]['store_id']}/{day}", headers=headers, timeout=10
    )
    counts: dict[str, int] = {}
    for s in stores:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    ok = health.status_code == 200 and detail.status_code == 200 and bool(stores)
    return {"ok": ok, "stores": len(stores), "states": counts}


def stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    """Stop a child and its own children (npm spawns node)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(  # noqa: S603
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],  # noqa: S607
            capture_output=True,
            check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()


def ensure_frontend_deps() -> bool:
    npm = shutil.which("npm")
    if npm is None:
        log("npm not found: install Node 20+ to start the frontend")
        return False
    if not (ROOT / "frontend" / "node_modules").exists():
        log("installing frontend dependencies (first run only) ...")
        subprocess.run([npm, "ci"], cwd=ROOT / "frontend", check=True)  # noqa: S603
    return True


def main(argv: list[str] | None = None) -> int:
    load_env()
    ap = argparse.ArgumentParser(prog="run.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", "--nights", dest="days", type=int, default=None)
    ap.add_argument("--faults", type=int, default=None, help="default: two thirds of the days")
    ap.add_argument("--seed", type=int, default=dataset.DEFAULT_SEED)
    ap.add_argument("--profile", default=dataset.DEFAULT_PROFILE)
    ap.add_argument("--rebuild", action="store_true", help="regenerate the selected dataset")
    ap.add_argument("--reset-data", action="store_true", help="restart from the pristine snapshot")
    ap.add_argument("--api-only", action="store_true", help="do not start the frontend")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-serve", action="store_true", help="prepare data, smoke-check, then exit")
    args = ap.parse_args(argv)

    api_port = int(os.environ.get("API_PORT", "8000"))
    ui_port = int(os.environ.get("UI_PORT", "5173"))
    busy = [p for p in (api_port, ui_port) if port_in_use(p)]
    if busy and not args.no_serve:
        log(f"port(s) {busy} already in use: stop the other instance first (Ctrl+C in its window)")
        return 2

    # 1) dataset: explicit parameters win, then the active selection, then the defaults
    explicit = args.days is not None or args.faults is not None
    active = None if explicit else dataset.get_active()
    if active and (dataset.dataset_path(active) / "dataset.db").exists() and not args.rebuild:
        folder = dataset.dataset_path(active)
        log(f"using active dataset {active}")
    else:
        folder = dataset.ensure_dataset(
            args.days or dataset.DEFAULT_DAYS,
            args.faults,
            profile=args.profile,
            seed=args.seed,
            rebuild=args.rebuild,
        )
    dataset.set_active(folder.name)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    db = dataset.working_db(folder, reset=args.reset_data or args.rebuild)
    day = manifest["contents"]["last_date"]

    # 2) API (Flask) as its own process
    users, passwords = build_users()
    env = {
        **os.environ,
        "DATABASE_PATH": str(db),
        "JWT_SIGNING_KEY": signing_key(),
        "JWT_ACCESS_TOKEN_MINUTES": os.environ.get("JWT_ACCESS_TOKEN_MINUTES", "480"),
        "API_USERS": users,
        "API_PORT": str(api_port),
    }
    stop = threading.Event()
    threading.Thread(target=command_loop, args=(db, stop), daemon=True).start()
    api = subprocess.Popen([sys.executable, "-m", "backend.api"], env=env, cwd=ROOT)
    ui: subprocess.Popen[bytes] | None = None
    try:
        base = f"http://127.0.0.1:{api_port}"
        wait_up(f"{base}/healthz", api)
        result = smoke(base, passwords[LOCAL_USER], day)
        log(f"smoke check {'PASSED' if result['ok'] else 'FAILED'}: {result}")
        if not result["ok"]:
            return 1
        if args.no_serve:
            return 0

        # 3) frontend (Vite) as its own process
        url = f"http://127.0.0.1:{ui_port}"
        if not args.api_only and ensure_frontend_deps():
            ui_env = {
                **os.environ,
                "VITE_API_URL": "/api/v1",
                "VITE_USE_MOCKS": "false",
                "E2E_PROXY": base,
            }
            npm = shutil.which("npm") or "npm"
            ui = subprocess.Popen(  # noqa: S603
                [npm, "run", "dev", "--", "--host", "127.0.0.1", "--port", str(ui_port)],
                cwd=ROOT / "frontend",
                env=ui_env,
            )
            wait_up(url, ui, tries=120)
            if not args.no_browser:
                webbrowser.open(url)
        log(f"API  {base}/api/v1   (health {base}/healthz)")
        if ui:
            log(f"UI   {url}   dataset {folder.name}, newest business date {day}")
            log(f"sign in as {LOCAL_USER} (password: see README; not printed)")
        log("Ctrl+C to stop")
        while api.poll() is None and (ui is None or ui.poll() is None):
            time.sleep(1)
        return 0 if api.poll() is None else api.returncode or 1
    except KeyboardInterrupt:
        return 0
    finally:
        stop.set()
        stop_process(ui)
        stop_process(api)


if __name__ == "__main__":
    sys.exit(main())
