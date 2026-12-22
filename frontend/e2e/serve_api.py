"""E2E fixture: a small generated dataset (6 days, 6 faults, built once and cached in data/e2e) copied to a temp database, then
the real Flask API on 127.0.0.1:8000 with a viewer and an approver, plus the release-command loop. Used only by
Playwright (`npm run e2e`); run from the repository root."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import bcrypt

import eval.dataset as dataset
from run import command_loop

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / "e2e"


def main() -> int:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dataset.DATASET_DIR = CACHE_DIR  # the seed's work folders live here too
    end = dataset.window_end()
    cache = CACHE_DIR / f"seed-6d-6f-{end.isoformat()}-v1.db"
    if not cache.exists():
        part = cache.with_suffix(".part")
        dataset.build_seed(6, 6, part)
        part.replace(cache)
    db = Path(tempfile.mkdtemp(prefix="e2e-")) / "posrecon.db"
    shutil.copy(cache, db)
    users = [
        {"username": "e2e", "password_hash": bcrypt.hashpw(b"e2e-password", bcrypt.gensalt(4)).decode(), "role": "viewer"},
        {"username": "e2e-approver", "password_hash": bcrypt.hashpw(b"e2e-password", bcrypt.gensalt(4)).decode(), "role": "approver"},
    ]  # fmt: skip
    threading.Thread(target=command_loop, args=(db, threading.Event()), daemon=True).start()
    env = {
        **os.environ, "DATABASE_PATH": str(db), "JWT_SIGNING_KEY": "e2e-signing-key-" + "x" * 32,
        "API_USERS": json.dumps(users), "API_PORT": os.environ.get("API_PORT", "8000"), "E2E_DAY": end.isoformat(),
    }  # fmt: skip
    print(f"[e2e] seeded {db} newest business date {end}", flush=True)
    return subprocess.call([sys.executable, "-m", "backend.api"], env=env)  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
