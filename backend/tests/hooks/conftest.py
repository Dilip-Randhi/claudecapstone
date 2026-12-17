"""Helpers to run the Claude Code hooks exactly as the harness does: event JSON on stdin, exit code out."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
HOOKS = REPO / ".claude" / "hooks"


def run_hook(
    script: str, event: dict, project: Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project or REPO)}
    return subprocess.run(  # noqa: S603
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )


def git(cwd: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo_on_main(tmp_path: Path) -> Path:
    """Throwaway git repo whose main branch already contains migration 0001."""
    git(tmp_path, "init", "-b", "main")
    mig = tmp_path / "db" / "migrations" / "versions"
    mig.mkdir(parents=True)
    (mig / "0001_init.py").write_text("# merged\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-m", "init")
    return tmp_path
