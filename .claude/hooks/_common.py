"""Shared helpers for Claude Code hooks. Standard library only.

Hook contract (Claude Code 2.1.x): the event JSON arrives on stdin; exit code 2 blocks the action
(PreToolUse) or feeds stderr back to the agent (PostToolUse / Stop); exit 0 allows.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

PROTECTED_DIR_SEGMENTS = {"secrets", "truth"}
# Authorized local configuration files (human decision 2026-12-17, docs/open-decisions.md OD-6).
# Every OTHER env variant (.env.production, .env.staging, ...) stays protected.
ALLOWED_ENV_FILES = {".env", ".env.example"}
PRINT_VERBS = {
    "cat",
    "type",
    "head",
    "tail",
    "less",
    "more",
    "grep",
    "rg",
    "egrep",
    "fgrep",
    "awk",
    "sort",
    "xxd",
    "od",
    "strings",
    "get-content",
    "gc",
    "printenv",
    "env",
    "set",
}
MIGRATIONS_DIR = "db/migrations/versions"
WORKFLOWS_DIR = ".github/workflows"


def load_event() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        block("hook received unparseable input; refusing to continue (fail closed).")
    return data if isinstance(data, dict) else {}


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def block(message: str) -> NoReturn:
    print(f"BLOCKED by project hook: {message}", file=sys.stderr)
    sys.exit(2)


def norm(path: str) -> str:
    return path.replace("\\", "/").strip().strip("\"'")


def rel_to_project(path: str) -> str:
    """Project-relative POSIX path when the path is inside the project, else the normalised input."""
    p = norm(path)
    root = project_dir().as_posix().rstrip("/")
    if re.match(r"^[A-Za-z]:/", p) or p.startswith("/"):
        pl = p.lower()
        if pl.startswith(root.lower() + "/"):
            return p[len(root) + 1 :]
    return p[2:] if p.startswith("./") else p


def is_secret_path(path: str) -> bool:
    """True for protected paths: a segment named secrets/truth, or an env variant other than the
    authorized .env / .env.example (case-insensitive)."""
    p = norm(path)
    if not p:
        return False
    parts = [s for s in p.split("/") if s not in ("", ".")]
    if not parts:
        return False
    if any(s.lower() in PROTECTED_DIR_SEGMENTS for s in parts):
        return True
    return any(s.lower().startswith(".env") and s.lower() not in ALLOWED_ENV_FILES for s in parts)


def is_env_file(path: str) -> bool:
    """True for the authorized local env files (.env, .env.example)."""
    parts = [s for s in norm(path).split("/") if s not in ("", ".")]
    return bool(parts) and parts[-1].lower() in ALLOWED_ENV_FILES


def split_commands(command: str) -> list[list[str]]:
    """Split a shell command line into simple commands, each tokenised (best effort)."""
    out: list[list[str]] = []
    for seg in re.split(r"&&|\|\||[;|\n]", command):
        seg = seg.strip()
        if not seg:
            continue
        try:
            toks = shlex.split(seg.replace("\\", "/"), posix=True)
        except ValueError:
            toks = seg.split()
        if toks:
            out.append(toks)
    return out


def git(*args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(project_dir()), *args],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def venv_python() -> str | None:
    root = project_dir()
    for cand in (root / ".venv/Scripts/python.exe", root / ".venv/bin/python"):
        if cand.exists():
            return str(cand)
    return None
