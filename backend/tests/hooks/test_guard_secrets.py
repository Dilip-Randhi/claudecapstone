import pytest
from conftest import run_hook


def read(path: str) -> dict:
    return {"tool_name": "Read", "tool_input": {"file_path": path}}


def bash(cmd: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


@pytest.mark.parametrize(
    "event",
    [
        read("./.env.local"),
        read("deploy/.env.production"),
        read(".env.staging"),
        read("secrets/db.txt"),
        read("truth/ground_truth.json"),
        read(r"D:\Claude Training\Capstone\truth\lines.csv"),
        read("generator/output/truth/day.json"),
        {"tool_name": "Edit", "tool_input": {"file_path": "web/.env.production"}},
        {"tool_name": "Write", "tool_input": {"file_path": "secrets/new.txt"}},
        {"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "truth"}},
        {"tool_name": "Glob", "tool_input": {"pattern": "secrets/**"}},
        bash("cat .env"),  # printing credentials to the terminal is blocked even for .env
        bash("head -3 .env.example"),
        bash("Get-Content .env"),
        bash("cat secrets/key.pem"),
        bash(r"type truth\lines.csv"),
        bash("head -5 ./.env.local && echo ok"),
        bash("grep -r KEY --include=* truth/"),
        bash("python tool.py --file=.env.production"),
    ],
)
def test_protected_access_is_blocked(event: dict) -> None:
    r = run_hook("guard_secrets.py", event)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "BLOCKED" in r.stderr


@pytest.mark.parametrize(
    "event",
    [
        read("backend/src/posrecon/clock.py"),
        read(".env"),  # authorized local config (OD-6 resolved 2026-12-17)
        read(".env.example"),
        {"tool_name": "Edit", "tool_input": {"file_path": ".env"}},
        {"tool_name": "Write", "tool_input": {"file_path": ".env.example"}},
        bash("make up"),
        read("docs/environment-notes.md"),
        read("src/truthful.py"),
        {"tool_name": "Edit", "tool_input": {"file_path": "eval/runner.py"}},
        bash("ls src"),
        bash('git commit -m "explain truth/ and .env rules in docs"'),
        bash("make test scenarios"),
    ],
)
def test_normal_access_is_allowed(event: dict) -> None:
    r = run_hook("guard_secrets.py", event)
    assert r.returncode == 0, r.stderr


def test_garbage_input_fails_closed(tmp_path) -> None:
    import os
    import subprocess
    import sys

    from conftest import HOOKS

    r = subprocess.run(  # noqa: S603
        [sys.executable, str(HOOKS / "guard_secrets.py")],
        input="not json",
        capture_output=True,
        text=True,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)},
        check=False,
    )
    assert r.returncode == 2
