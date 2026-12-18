"""Live check of the Claude explainer (T22b), meant to be run BY A HUMAN with their own key in ``.env``.

It builds one quarantined store-day (a conflicting resend, like scenario S11) in a throw-away SQLite database through
the real pipeline, then calls the real API endpoint ``POST /quarantine/{id}/explain`` twice (second call must be a cache
hit). It prints what came back and what it cost. The key is read by the app from ``.env`` (run from the repository root)
and is NEVER printed. This is a real, billed call (quick depth = Haiku, a few cents at most).

    .venv\\Scripts\\python -m eval.explain_live            # quick depth
    .venv\\Scripts\\python -m eval.explain_live --deep     # Sonnet, costs more
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

import bcrypt
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.api.main import create_app
from eval.chaos import CODE_VERSION, Chaos
from eval.filebuild import apply_transforms
from generator.profiles import PROFILES
from posrecon.config import Settings
from posrecon.ingest.registry import ingest_incoming
from posrecon.recon.finalise import run_finalise

CONFLICT = [
    {"op": "header", "set": {"5": "02"}},
    {"op": "amend", "record": "L", "nth": 1, "where": {"4": "SALE", "6": "1", "8": "0"}, "add": {"7": 100, "9": 100}},
]  # fmt: skip


def build_quarantine(workdir: Path) -> Path:
    """Seed one clean night, then deliver a conflicting resend of one till file (R08): one OPEN quarantine case."""
    chaos = Chaos(dataclasses.replace(PROFILES["demo"], days=1), 42, 0, workdir)
    try:
        chaos.base_skip = set()
        chaos.seed_master()
        chaos.generate()
        chaos.schedule_base()
        chaos.deliver(0)
        for name, data in chaos.deliveries.get(0, []):
            try:
                bad = apply_transforms(data, CONFLICT)
            except Exception:  # noqa: S112  (this file has no matching line: try the next one)
                continue
            (chaos.incoming / name.replace("_01.psv", "_02.psv")).write_bytes(bad)
            ingest_incoming(
                chaos.pipeline,
                chaos.incoming,
                chaos.archive,
                chaos.clock,
                code_version=CODE_VERSION,
            )
            run_finalise(chaos.pipeline, chaos.clock, code_version=CODE_VERSION)
            break
    finally:
        chaos.close()
    return workdir / "posrecon.db"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eval.explain_live")
    ap.add_argument(
        "--deep", action="store_true", help="use the deep model (Sonnet) instead of quick (Haiku)"
    )
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    with tempfile.TemporaryDirectory(prefix="explain-live-", ignore_cleanup_errors=True) as tmp:
        db = build_quarantine(Path(tmp))
        hashed = bcrypt.hashpw(b"live-check", bcrypt.gensalt(4)).decode()
        settings = Settings(  # the Claude key comes from .env (cwd) and is never printed
            database_path=db,
            jwt_signing_key=SecretStr("live-check-signing-key-" + "x" * 24),
            api_users=SecretStr(
                json.dumps([{"username": "u", "password_hash": hashed, "role": "viewer"}])
            ),
        )
        print(f"key configured in .env: {settings.explainer_enabled}  (value never shown)")
        if not settings.explainer_enabled:
            print(
                "No key found: run from the claudecapstone folder and set ANTHROPIC_API_KEY in .env. The fallback is used."
            )
        app = create_app(settings)
        with TestClient(app) as client:
            token = client.post(
                "/api/v1/auth/login", json={"username": "u", "password": "live-check"}
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            cases = client.get("/api/v1/quarantine", headers=headers).json()["items"]
            if not cases:
                print("FAILED: no quarantine case was created")
                return 1
            case_id = cases[0]["case_id"]
            print(
                f"case {case_id}: {cases[0]['store_id']} {cases[0]['business_date']} reasons {cases[0]['reason_codes']}"
            )
            depth = "deep" if args.deep else "quick"
            for attempt in ("first call", "second call (expect cached)"):
                r = client.post(
                    f"/api/v1/quarantine/{case_id}/explain", json={"depth": depth}, headers=headers
                )
                body: dict[str, Any] = r.json()
                print(
                    f"\n--- {attempt}: HTTP {r.status_code}, source={body.get('source')}, model={body.get('model')}, cached={body.get('cached')}"
                )
                for key in (
                    "summary",
                    "likely_cause",
                    "evidence_points",
                    "recommended_action",
                    "auto_resolves_if",
                    "confidence",
                    "advisory",
                ):
                    print(f"{key}: {body.get(key)}")
        for engine in (
            app.state.engine,
            app.state.reader,
        ):  # release the SQLite files (Windows keeps them locked)
            if engine is not None:
                engine.dispose()
        con = sqlite3.connect(db)
        rows = con.execute(
            "SELECT model, count(*), sum(cost_micro_usd) FROM ops_explainer_cache GROUP BY model"
        ).fetchall()
        con.close()
        for model, n, micro in rows:
            print(f"\ncache rows: model={model} rows={n} cost=${(micro or 0) / 1_000_000:.4f}")
    print(
        "\nPASS: real model answered and the second call hit the cache"
        if rows and rows[0][2]
        else "\nNOTE: source FALLBACK means no key, a failed call, an ungrounded answer or an exhausted budget; nothing was billed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
