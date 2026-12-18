"""E2E fixture: seed a small SQLite database through the real pipeline (demo profile, 2 simulated nights), then serve
the real FastAPI app on 127.0.0.1:8000. Used only by Playwright (`npm run e2e`); run from the repository root."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import bcrypt

from eval.chaos import Chaos
from eval.load import freshness
from generator.profiles import PROFILES


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="e2e-"))
    chaos = Chaos(dataclasses.replace(PROFILES["demo"], days=2), 42, 0, tmp)
    try:
        chaos.base_skip = set()
        chaos.seed_master()
        chaos.generate()
        chaos.schedule_base()
        freshness(chaos, 2)
        day = (chaos.profile.start_date + timedelta(days=1)).isoformat()
    finally:
        chaos.close()
    (tmp / "day.txt").write_text(day)
    hashed = bcrypt.hashpw(b"e2e-password", bcrypt.gensalt(4)).decode()
    env = {
        **os.environ, "DATABASE_PATH": str(tmp / "posrecon.db"), "JWT_SIGNING_KEY": "e2e-signing-key-" + "x" * 32,
        "API_USERS": json.dumps([{"username": "e2e", "password_hash": hashed, "role": "viewer"}]),
        "E2E_DAY": day,
    }  # fmt: skip
    print(f"[e2e] seeded {tmp} business date {day}", flush=True)
    return subprocess.call([sys.executable, "-m", "uvicorn", "backend.api.main:app", "--port", "8000"], env=env)  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
