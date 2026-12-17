"""PostToolUse (Edit|Write|MultiEdit): ruff format + ruff check (+ mypy for src/posrecon); eslint for web/.

Exit 2 feeds the findings back to the agent. Missing tooling => warning only (exit 0).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from _common import load_event, norm, project_dir, rel_to_project, venv_python


def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)
    return p.returncode, (p.stdout + p.stderr).strip()


def warn(msg: str) -> None:
    print(json.dumps({"systemMessage": f"post_edit_lint: {msg}"}))


def lint_python(path: Path, rel: str) -> list[str]:
    py = venv_python() or sys.executable
    root = project_dir()
    # Pass a project-relative path: ruff's per-file-ignores globs do not match absolute Windows paths
    # whose drive letter case differs from the project root (harness sends lowercase "d:").
    target = rel if not Path(rel).is_absolute() else str(path)
    problems: list[str] = []
    steps = [
        ("ruff format", [py, "-m", "ruff", "format", "--force-exclude", target]),
        ("ruff check", [py, "-m", "ruff", "check", "--force-exclude", target]),
    ]
    if rel.startswith("backend/src/posrecon/") and rel.endswith(".py"):
        steps.append(("mypy --strict", [py, "-m", "mypy", target]))
    for name, cmd in steps:
        code, out = run(cmd, root)
        if "No module named" in out and code != 0:
            warn(f"{name} skipped (tool not installed; run `make setup`).")
            return problems
        if code != 0:
            problems.append(f"[{name}] {out}")
    return problems


def lint_web(path: Path, rel: str) -> list[str]:
    web = project_dir() / "frontend"
    eslint = web / "node_modules" / ".bin" / ("eslint.cmd" if sys.platform == "win32" else "eslint")
    if not eslint.exists():
        warn("eslint skipped (frontend/node_modules missing; run `make setup`).")
        return []
    code, out = run([str(eslint), str(path)], web)
    return [f"[eslint] {out}"] if code != 0 else []


def main() -> None:
    event = load_event()
    raw = (event.get("tool_input") or {}).get("file_path")
    if not raw:
        return
    path = Path(norm(str(raw)))
    if not path.is_absolute():
        path = project_dir() / path
    if not path.exists():
        return
    rel = rel_to_project(str(path))
    problems: list[str] = []
    if path.suffix == ".py":
        problems = lint_python(path, rel)
    elif path.suffix in {".ts", ".tsx"} and rel.startswith("frontend/"):
        problems = lint_web(path, rel)
    if problems:
        print(
            f"Lint/type problems in {rel}; fix before continuing:\n" + "\n".join(problems),
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
