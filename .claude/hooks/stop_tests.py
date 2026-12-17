"""Stop hook: run the relevant tests before the agent may declare a task complete (plan 19.3).

Failing tests => exit 2 with the failure tail on stderr, which is returned to the agent. Never loops:
exits 0 when `stop_hook_active` is set. Missing tooling => visible warning, not a block.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from _common import git, load_event, project_dir, venv_python

PY_DIRS = ("backend/", "generator/", "eval/", "scripts/", "db/")


def changed_files() -> list[str] | None:
    r = git("status", "--porcelain")
    if r is None or r.returncode != 0:
        return None  # not a git repo: be conservative and run everything
    return [line[3:].strip().strip('"') for line in r.stdout.splitlines() if line.strip()]


def run(cmd: list[str], cwd: Path, timeout: int = 150) -> tuple[int, str]:
    try:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return 1, f"timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return 127, str(exc)
    return p.returncode, (p.stdout + p.stderr).strip()


def main() -> None:
    event = load_event()
    if event.get("stop_hook_active"):
        return
    root = project_dir()
    files = changed_files()
    if files is not None and not files:
        return
    py_touched = files is None or any(f.startswith(PY_DIRS) for f in files)
    web_touched = files is not None and any(f.startswith("frontend/") for f in files)
    failures: list[str] = []

    if py_touched:
        py = venv_python() or sys.executable
        code, out = run([py, "-m", "pytest", "--version"], root, 30)
        if code != 0:
            print(
                json.dumps(
                    {
                        "systemMessage": "stop_tests: pytest not installed; tests NOT run (make setup)."
                    }
                )
            )
        else:
            tests = [
                d
                for d in ("backend/tests/unit", "backend/tests/property", "generator/tests")
                if (root / d).exists()
            ]
            if tests:
                code, out = run(
                    [
                        py,
                        "-m",
                        "pytest",
                        *tests,
                        "-q",
                        "-x",
                        "--no-header",
                        "-p",
                        "no:cacheprovider",
                    ],
                    root,
                )
                if code not in (0, 5):  # 5 = nothing collected
                    failures.append("pytest failed:\n" + "\n".join(out.splitlines()[-60:]))
            if (root / "scripts/check_boundaries.py").exists():
                code, out = run([py, "scripts/check_boundaries.py"], root, 60)
                if code != 0:
                    failures.append("architecture boundary check failed:\n" + out[-2000:])

    node_modules = root / "frontend" / "node_modules"
    if web_touched and node_modules.exists():
        code, out = run(
            [shutil.which("npm") or "npm", "--prefix", "frontend", "run", "typecheck", "--silent"],
            root,
        )
        if code != 0:
            failures.append("web typecheck failed:\n" + "\n".join(out.splitlines()[-40:]))

    if failures:
        print(
            "Do NOT declare the task complete. Fix these first:\n\n" + "\n\n".join(failures),
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
