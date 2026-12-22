"""Architecture boundary check (pre-commit + CI + Stop hook). Standard library only.

Rules (CLAUDE.md "Architecture boundaries", plan 19.3, ADR-004/006/010):
  1. backend/src/posrecon never imports flask/werkzeug/fastapi/starlette/dagster/generator/api/orchestration/eval.
  2. backend/src/ never references the truth/ path (ground truth is evaluator-only).
  3. backend/src/ never reads the clock directly (only posrecon/clock.py may).
  4. backend/src/ has no Decimal and no float-typed money-named identifiers (ADR-004).
  5. backend/api/ and backend/orchestration/ contain no SQL that writes landing/core/recon/publish/ref
     (api may write ops.command, ops.explainer_cache, audit.* only).
Exit 1 and list violations if any rule is broken.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_IMPORTS = {
    "flask",
    "werkzeug",
    "fastapi",
    "starlette",
    "dagster",
    "generator",
    "api",
    "orchestration",
    "eval",
}
MONEY_NAME = re.compile(
    r"(paise|amount|price|net|sales|returns|discount|cash|card|upi|delta)", re.I
)
TRUTH = re.compile(r"(^|[/\\])truth([/\\]|$)")
BUSINESS_WRITE = re.compile(
    r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+(landing|core|recon|publish|ref)\.",
    re.I,
)


def py_files(sub: str) -> list[Path]:
    base = ROOT / sub
    return sorted(base.rglob("*.py")) if base.exists() else []


def strings(tree: ast.AST) -> list[tuple[int, str]]:
    return [
        (n.lineno, n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def check_core(path: Path, out: list[str]) -> None:
    rel = path.relative_to(ROOT).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    is_clock = rel == "backend/src/posrecon/clock.py"
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        for name in names:
            if name.split(".")[0] in FORBIDDEN_IMPORTS:
                out.append(f"{rel}:{node.lineno}: forbidden import '{name}' in core library")
            if name == "decimal":
                out.append(f"{rel}:{node.lineno}: 'decimal' import; money is int paise (ADR-004)")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and not is_clock:
            attr, val = node.func.attr, node.func.value
            val_name = (
                val.id
                if isinstance(val, ast.Name)
                else (val.attr if isinstance(val, ast.Attribute) else "")
            )
            if attr in {"utcnow", "today"} or (attr == "now" and val_name in {"datetime", "dt"}):
                out.append(
                    f"{rel}:{node.lineno}: direct clock read '.{attr}()'; use posrecon.clock.Clock"
                )
            if attr == "time" and val_name == "time":
                out.append(f"{rel}:{node.lineno}: time.time(); use posrecon.clock.Clock")
        for ann, target in _annotated(node):
            if isinstance(ann, ast.Name) and ann.id == "float" and MONEY_NAME.search(target):
                out.append(
                    f"{rel}:{node.lineno}: float annotation on money-like name '{target}' (ADR-004)"
                )
    for lineno, s in strings(tree):
        if TRUTH.search(s):
            out.append(f"{rel}:{lineno}: references truth/ path; ground truth is evaluator-only")


def _annotated(node: ast.AST) -> list[tuple[ast.expr, str]]:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [(node.annotation, node.target.id)]
    if isinstance(node, ast.arg) and node.annotation is not None:
        return [(node.annotation, node.arg)]
    return []


def check_no_business_writes(path: Path, out: list[str]) -> None:
    rel = path.relative_to(ROOT).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    for lineno, s in strings(tree):
        if BUSINESS_WRITE.search(s):
            out.append(
                f"{rel}:{lineno}: SQL writes a business table; only src/posrecon may (pipeline is sole writer)"
            )


def main() -> int:
    violations: list[str] = []
    for p in py_files("backend/src"):
        check_core(p, violations)
    for sub in ("backend/api", "backend/orchestration"):
        for p in py_files(sub):
            check_no_business_writes(p, violations)
    if violations:
        print("Architecture boundary violations:", *violations, sep="\n  ", file=sys.stderr)
        return 1
    print("check_boundaries: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
