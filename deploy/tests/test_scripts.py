# ruff: noqa: S101, S603
"""Behaviour tests for deploy/*.sh and deploy/sqlite_backup.py (no Docker, no network, no cloud).

Run from the repo root:  pytest deploy/tests -q
NOTE for the lead: pyproject `testpaths` does not include deploy/tests; add it (or run this path explicitly).

Real `docker` is never reached: a fake `docker` first on PATH records every call, so the tests prove that
--dry-run performs no action and that rollback/deploy call docker only when they should.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1]
SCRIPTS = ["backup.sh", "restore.sh", "rollback.sh", "deploy.sh", "smoke.sh"]


def _find_bash() -> str | None:
    env = os.environ.get("BASH_EXE")
    if env:
        return env
    found = shutil.which("bash")
    if found and "windowsapps" not in found.lower() and "system32" not in found.lower():
        return found
    git = shutil.which("git")
    if git:
        for rel in ("../../usr/bin/bash.exe", "../../bin/bash.exe"):
            cand = (Path(git).parent / rel).resolve()
            if cand.exists():
                return str(cand)
    return None


BASH = _find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")


@pytest.fixture
def fake_env(tmp_path: Path) -> dict[str, object]:
    """Environment with a recording fake docker first on PATH and state under tmp_path."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "docker_calls.log"
    fake = bindir / "docker"
    fake.write_text(
        f'#!/usr/bin/env bash\necho "$@" >> "{calls.as_posix()}"\nexit 0\n', newline="\n"
    )
    fake.chmod(0o755)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bindir.as_posix()}{os.pathsep}{env['PATH']}",
            "STATE_DIR": (tmp_path / "state").as_posix(),
            "DEPLOY_DIR": DEPLOY.as_posix(),
            "PYTHON": sys.executable.replace("\\", "/"),
            "GHCR_OWNER": "acme",
        }
    )
    (tmp_path / "state").mkdir()
    return {"env": env, "calls": calls, "state": tmp_path / "state", "tmp": tmp_path}


def sh(script: str, *args: str, env: dict[str, str], stdin: str | None = None):
    assert BASH is not None
    return subprocess.run(
        [BASH, (DEPLOY / script).as_posix(), *args],
        env=env,
        capture_output=True,
        text=True,
        input=stdin,
        timeout=120,
        check=False,
    )


def docker_calls(fx: dict[str, object]) -> list[str]:
    calls = fx["calls"]
    assert isinstance(calls, Path)
    return calls.read_text().splitlines() if calls.exists() else []


class _Health(BaseHTTPRequestHandler):
    status = 200

    def do_GET(self) -> None:
        self.send_response(type(self).status)
        self.end_headers()

    def log_message(self, *_: object) -> None:  # silence
        pass


@pytest.fixture
def health_server():
    servers: list[HTTPServer] = []

    def start(status: int) -> str:
        handler = type("H", (_Health,), {"status": status})
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    yield start
    for s in servers:
        s.shutdown()


# ---------------------------------------------------------------- static properties
@pytest.mark.parametrize("name", [*SCRIPTS, "lib.sh", "entrypoint.sh"])
def test_scripts_are_strict(name: str) -> None:
    text = (DEPLOY / name).read_text()
    assert text.startswith("#!"), name
    if name != "lib.sh":
        assert "set -euo pipefail" in text or "set -eu" in text, name
    assert "\r" not in text, f"{name} has CRLF line endings"


# ---------------------------------------------------------------- dry-run
@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("backup.sh", ["--dry-run"]),
        ("backup.sh", ["--dry-run", "--db", "x/none.db"]),
        ("restore.sh", ["--dry-run", "posrecon-20261217T020000Z.db"]),
        ("rollback.sh", ["--dry-run", "abc1234"]),
        ("deploy.sh", ["--dry-run", "abc1234"]),
        ("smoke.sh", ["--dry-run"]),
    ],
)
def test_dry_run_prints_and_performs_nothing(fake_env, script: str, args: list[str]) -> None:
    env = dict(fake_env["env"])
    if script in {"backup.sh", "restore.sh"}:
        env["BACKUP_MODE"] = (
            "compose" if script == "restore.sh" or "x/none.db" not in args else "local"
        )
    res = sh(script, *args, env=env)
    assert res.returncode == 0, res.stderr
    assert "DRY-RUN" in res.stdout
    assert docker_calls(fake_env) == [], "dry-run must not invoke docker"
    assert not (fake_env["state"] / "last_good").exists()


def test_rollback_dry_run_uses_last_good_and_does_not_rewrite_it(fake_env) -> None:
    last_good = fake_env["state"] / "last_good"
    last_good.write_text("goodsha1\n")
    res = sh("rollback.sh", "--dry-run", env=fake_env["env"])
    assert res.returncode == 0, res.stderr
    assert "TAG=goodsha1" in res.stdout
    assert last_good.read_text() == "goodsha1\n"


def test_rollback_requires_a_tag_when_no_last_good(fake_env) -> None:
    res = sh("rollback.sh", "--dry-run", env=fake_env["env"])
    assert res.returncode == 2
    assert "last_good" in res.stderr


@pytest.mark.parametrize("bad", ["../etc", "a b", "x;rm", "-rf"])
def test_invalid_tags_are_rejected(fake_env, bad: str) -> None:
    for script in ("rollback.sh", "deploy.sh"):
        res = sh(script, "--dry-run", bad, env=fake_env["env"])
        assert res.returncode != 0


# ---------------------------------------------------------------- rollback / health gate
def test_rollback_records_last_good_only_after_health_pass(fake_env, health_server) -> None:
    env = dict(fake_env["env"])
    env["SMOKE_BASE_URL"] = health_server(200)
    res = sh("rollback.sh", "goodsha2", env=env)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (fake_env["state"] / "last_good").read_text().strip() == "goodsha2"
    assert any("up -d" in c for c in docker_calls(fake_env))


def test_rollback_failure_alerts_and_keeps_last_good(fake_env, health_server) -> None:
    last_good = fake_env["state"] / "last_good"
    last_good.write_text("goodsha1\n")
    env = dict(fake_env["env"])
    env["SMOKE_BASE_URL"] = health_server(503)
    env["READY_TIMEOUT"] = "0"
    res = sh("rollback.sh", "badsha", env=env)
    assert res.returncode == 1
    assert "ALERT: ROLLBACK_FAILED" in res.stderr
    assert last_good.read_text() == "goodsha1\n"


def test_deploy_failure_rolls_back_to_previous_tag(fake_env, health_server) -> None:
    (fake_env["state"] / "last_good").write_text("goodsha1\n")
    env = dict(fake_env["env"])
    env["SMOKE_BASE_URL"] = health_server(503)
    env["READY_TIMEOUT"] = "0"
    res = sh("deploy.sh", "newsha", env=env)
    assert res.returncode == 1
    assert "ALERT: DEPLOY_FAILED" in res.stderr
    assert "rolling back to goodsha1" in res.stdout
    assert (fake_env["state"] / "last_good").read_text() == "goodsha1\n"


def test_deploy_success_records_new_tag(fake_env, health_server) -> None:
    env = dict(fake_env["env"])
    env["SMOKE_BASE_URL"] = health_server(200)
    env["READY_TIMEOUT"] = "0"
    res = sh("deploy.sh", "newsha", env=env)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (fake_env["state"] / "last_good").read_text().strip() == "newsha"
    assert "first deploy" in res.stdout  # no previous release, backup skipped


def test_smoke_pass_and_fail(health_server, fake_env) -> None:
    env = dict(fake_env["env"])
    ok = sh("smoke.sh", "--base-url", health_server(200), env=env)
    assert ok.returncode == 0 and "PASS" in ok.stdout
    bad = sh("smoke.sh", "--base-url", health_server(503), env=env)
    assert bad.returncode == 1 and "FAIL" in bad.stderr


# ---------------------------------------------------------------- backup / restore (real SQLite)
def _make_db(path: Path, rows: int) -> None:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS t(x INTEGER)")
    conn.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(rows)])
    conn.commit()
    conn.close()


def _count(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT count(*) FROM t").fetchone()[0])
    finally:
        conn.close()


def test_backup_is_consistent_and_retention_is_applied(fake_env) -> None:
    tmp = fake_env["tmp"]
    db = tmp / "posrecon.db"
    _make_db(db, 10)
    dest = tmp / "backups"
    for i in range(3):
        env = dict(fake_env["env"])
        env["BACKUP_STAMP"] = f"20261217T02000{i}Z"
        res = sh(
            "backup.sh", "--db", db.as_posix(), "--dest", dest.as_posix(), "--keep", "2", env=env
        )
        assert res.returncode == 0, res.stdout + res.stderr
        assert "BACKUP_OK" in res.stdout
    kept = sorted(p.name for p in dest.glob("posrecon-*.db"))
    assert kept == ["posrecon-20261217T020001Z.db", "posrecon-20261217T020002Z.db"]
    assert _count(dest / kept[-1]) == 10


def test_backup_missing_db_fails(fake_env) -> None:
    res = sh("backup.sh", "--db", (fake_env["tmp"] / "nope.db").as_posix(), env=fake_env["env"])
    assert res.returncode != 0


def test_restore_replaces_db_and_removes_stale_wal_and_shm(fake_env) -> None:
    tmp = fake_env["tmp"]
    db = tmp / "posrecon.db"
    _make_db(db, 5)
    dest = tmp / "backups"
    env = dict(fake_env["env"])
    env["BACKUP_STAMP"] = "20261217T020000Z"
    assert (
        sh("backup.sh", "--db", db.as_posix(), "--dest", dest.as_posix(), env=env).returncode == 0
    )
    backup = dest / "posrecon-20261217T020000Z.db"

    _make_db(db, 7)  # live db drifts (12 rows) after the backup
    (tmp / "posrecon.db-wal").write_bytes(b"stale")
    (tmp / "posrecon.db-shm").write_bytes(b"stale")
    res = sh("restore.sh", "--db", db.as_posix(), backup.as_posix(), env=fake_env["env"])
    assert res.returncode == 0, res.stdout + res.stderr
    assert "RESTORE_OK" in res.stdout
    assert _count(db) == 5
    assert not (tmp / "posrecon.db-wal").exists()
    assert not (tmp / "posrecon.db-shm").exists()
    assert list(tmp.glob("posrecon.db.pre-restore-*")), "previous file must be kept"


def test_restore_rejects_corrupt_backup_and_leaves_db_untouched(fake_env) -> None:
    tmp = fake_env["tmp"]
    db = tmp / "posrecon.db"
    _make_db(db, 4)
    bad = tmp / "posrecon-20261217T020000Z.db"
    bad.write_bytes(b"this is not a sqlite database" * 100)
    res = sh("restore.sh", "--db", db.as_posix(), bad.as_posix(), env=fake_env["env"])
    assert res.returncode != 0
    assert _count(db) == 4
