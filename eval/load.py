"""Load and freshness test (T25, brd NFRs): one simulated night at eval-profile size, API at 20 concurrent users.

Freshness: the last night's files (all 40 stores) land together; the wall-clock from "files dropped" to "every
store-day published" is an UPPER BOUND for the per-store-day arrival-to-publication p95 (a single batch, not a
distribution). API: a real uvicorn process serves the resulting SQLite file to 20 threads for a fixed time.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import bcrypt
import httpx

from eval.chaos import CODE_VERSION, Chaos, pct
from generator.profiles import PROFILES
from posrecon.ingest.registry import ingest_incoming
from posrecon.recon.finalise import run_finalise

PORT = 8765
MAP_STORE_DAY = ("/api/v1/stores", "/api/v1/store-days/")


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, (95 * len(ordered) + 99) // 100 - 1)] * 1000, 1)


def freshness(chaos: Chaos, nights: int) -> dict[str, Any]:
    t_files = 0
    for slot in range(nights):
        chaos.clock.set(chaos.t0 + timedelta(days=1 + slot, minutes=5))
        files = chaos.deliveries.get(slot, [])
        for name, data in files:
            (chaos.incoming / name).write_bytes(data)
        start = time.perf_counter()
        ingest_incoming(
            chaos.pipeline, chaos.incoming, chaos.archive, chaos.clock, code_version=CODE_VERSION
        )
        run_finalise(chaos.pipeline, chaos.clock, code_version=CODE_VERSION)
        elapsed = time.perf_counter() - start
        t_files = len(files)
    store_days = chaos.q(
        "SELECT count(*) FROM recon_store_day_state WHERE business_date = :d",
        d=(chaos.profile.start_date + timedelta(days=nights - 1)).isoformat(),
    )[0][0]
    published = chaos.q(
        "SELECT count(*) FROM publish_store_day_sales WHERE business_date = :d AND superseded_at IS NULL",
        d=(chaos.profile.start_date + timedelta(days=nights - 1)).isoformat(),
    )[0][0]
    window = 5 * 3600 + 55 * 60  # 00:05 arrival to the 06:00 cutoff
    return {
        "batch_seconds": round(elapsed, 1), "files_timed": t_files, "store_days_timed": store_days, "published_store_days": published,
        "files_per_second": round(t_files / elapsed, 2) if elapsed else 0.0,
        "published_by_0600_pct": pct(published if elapsed <= window else 0, store_days),
    }  # fmt: skip


def api_load(db: Path, users: int, seconds: int, day: str) -> dict[str, Any]:
    key = "load-test-signing-key-" + "x" * 24
    hashed = bcrypt.hashpw(b"load-pw", bcrypt.gensalt(4)).decode()
    env = {**os.environ, "DATABASE_PATH": str(db), "JWT_SIGNING_KEY": key,
           "API_USERS": json.dumps([{"username": "load", "password_hash": hashed, "role": "viewer"}])}  # fmt: skip
    proc = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.api.main:app",
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        env=env,
    )
    base = f"http://127.0.0.1:{PORT}"
    try:
        for _ in range(60):
            try:
                if httpx.get(base + "/healthz", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise RuntimeError("API did not start")
        token = httpx.post(
            base + "/api/v1/auth/login",
            json={"username": "load", "password": "load-pw"},
            timeout=10,
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        stores = [
            s["store_id"]
            for s in httpx.get(
                f"{base}/api/v1/stores?date={day}", headers=headers, timeout=10
            ).json()["items"]
        ]
        paths = [
            f"/api/v1/stores?date={day}",
            f"/api/v1/sales?date={day}",
            f"/api/v1/metrics/summary?date={day}",
            "/api/v1/alerts",
            "/api/v1/quarantine",
            "/api/v1/runs",
        ]
        paths += [f"/api/v1/store-days/{s}/{day}" for s in stores[:20]]
        lat_map: list[float] = []
        lat_all: list[float] = []
        by_path: dict[str, list[float]] = {}
        errors = [0]
        lock = threading.Lock()
        stop = time.perf_counter() + seconds

        def worker(i: int) -> None:
            with httpx.Client(headers=headers, timeout=30) as client:
                n = i
                while time.perf_counter() < stop:
                    path = paths[n % len(paths)]
                    n += 1
                    t0 = time.perf_counter()
                    try:
                        ok = client.get(base + path).status_code < 400
                    except httpx.HTTPError:
                        ok = False
                    dt = time.perf_counter() - t0
                    with lock:
                        lat_all.append(dt)
                        by_path.setdefault(
                            path.split("?")[0].rstrip("0123456789-/") or path, []
                        ).append(dt)
                        if path.startswith(MAP_STORE_DAY):
                            lat_map.append(dt)
                        errors[0] += not ok

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(users)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return {"users": users, "seconds": seconds, "requests": len(lat_all), "errors": errors[0],
                "p95_ms_map_store_day": p95(lat_map), "p95_ms_all": p95(lat_all),
                "p95_ms_by_path": {k: p95(v) for k, v in sorted(by_path.items())}}  # fmt: skip
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval.load")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--nights", type=int, default=3, help="simulated nights; the last one is timed")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument(
        "--keep-db", type=Path, default=None, help="copy the loaded database here for inspection"
    )
    ap.add_argument("--out", type=Path, default=Path("eval/results/load.json"))
    args = ap.parse_args(argv)
    profile = dataclasses.replace(PROFILES["eval"], days=args.nights)
    with tempfile.TemporaryDirectory(prefix="load-") as tmp:
        chaos = Chaos(profile, args.seed, 0, Path(tmp))
        try:
            chaos.base_skip = set()
            chaos.seed_master()
            chaos.generate()
            chaos.schedule_base()
            fresh = freshness(chaos, args.nights)
            day = (profile.start_date + timedelta(days=args.nights - 1)).isoformat()
        finally:
            chaos.close()
        if args.keep_db:
            shutil.copy(Path(tmp) / "posrecon.db", args.keep_db)
        api = api_load(Path(tmp) / "posrecon.db", args.users, args.seconds, day)
    result = {
        "seed": args.seed,
        "nights": args.nights,
        "files_timed": fresh["files_timed"],
        "store_days_timed": fresh["store_days_timed"],
        "freshness": fresh,
        "api": api,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"[load] freshness batch {fresh['batch_seconds']}s ({fresh['files_per_second']} files/s); API p95 map/store-day {api['p95_ms_map_store_day']} ms, errors {api['errors']} -> {args.out}"
    )
    return 0 if api["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
