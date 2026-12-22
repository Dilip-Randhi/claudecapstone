"""Static validation of the repository foundation (make validate / CI).

Checks: PDF 19.1 structure, CLAUDE.md rules, 12 ADRs, task plan T01-T30, BRD FR01-FR17, scenarios S01-S25,
settings.json permissions + hook wiring, skills/commands, Makefile targets/tabs, workflow YAML, markdown links,
no committed secrets files. Exit 1 on any failure. Behavioural hook tests live in tests/hooks.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []
checks = 0


def check(cond: bool, msg: str) -> None:
    global checks
    checks += 1
    if not cond:
        errors.append(msg)


def text(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


REQUIRED_PATHS = [
    "CLAUDE.md",
    "README.md",
    "Makefile",
    "pyproject.toml",
    "alembic.ini",
    ".gitignore",
    ".env.example",
    ".pre-commit-config.yaml",
    ".claude/settings.json",
    ".claude/hooks/guard_secrets.sh",
    ".claude/hooks/guard_migrations.py",
    ".claude/hooks/post_edit_lint.sh",
    ".claude/hooks/stop_tests.sh",
    ".claude/hooks/guard_bash.sh",
    ".claude/skills/add-scenario/SKILL.md",
    ".claude/skills/new-adr/SKILL.md",
    ".claude/skills/db-migration/SKILL.md",
    ".claude/skills/review-pr/SKILL.md",
    ".claude/commands",
    "docs/brd.md",
    "docs/design.md",
    "docs/task-plan.md",
    "docs/runbook.md",
    "docs/security.md",
    "docs/evaluation-report.md",
    "docs/review-log.md",
    "docs/one-page-summary.md",
    "docs/open-decisions.md",
    "docs/adr/template.md",
    "docs/reference/schema.sql",
    "docs/reference/merge.sql",
    "backend/src/posrecon/clock.py",
    "backend/src/posrecon/config.py",
    "backend/src/posrecon/money.py",
    "backend/src/posrecon/cli.py",
    "backend/src/posrecon/ingest/registry.py",
    "backend/src/posrecon/ingest/parser.py",
    "backend/src/posrecon/ingest/validate.py",
    "backend/src/posrecon/ingest/crc.py",
    "backend/src/posrecon/merge/stage.py",
    "backend/src/posrecon/merge/merge.sql",
    "backend/src/posrecon/merge/conflicts.py",
    "backend/src/posrecon/recon/rules.py",
    "backend/src/posrecon/recon/evaluate.py",
    "backend/src/posrecon/recon/state.py",
    "backend/src/posrecon/recon/finalise.py",
    "backend/src/posrecon/recon/release.py",
    "backend/src/posrecon/publish/publish.py",
    "backend/src/posrecon/publish/lineage.py",
    "backend/src/posrecon/publish/restatement.py",
    "backend/src/posrecon/backfill",
    "backend/src/posrecon/ops/alerts.py",
    "backend/src/posrecon/ops/metrics.py",
    "backend/src/posrecon/ops/invariants.py",
    "backend/src/posrecon/explainer/client.py",
    "backend/src/posrecon/explainer/evidence.py",
    "backend/src/posrecon/explainer/grounding.py",
    "backend/src/posrecon/explainer/fallback.py",
    "backend/src/posrecon/explainer/prompts/v1.md",
    "backend/orchestration",
    "backend/api",
    "frontend/package.json",
    "generator",
    "eval/runner.py",
    "eval/chaos.py",
    "eval/baseline_naive.py",
    "eval/report.py",
    "eval/scenarios",
    "db/migrations/env.py",
    "db/migrations/versions",
    "backend/tests/unit",
    "backend/tests/integration",
    "backend/tests/property",
    "deploy/compose.nonprod.yml",
    "deploy/Caddyfile",
    "deploy/rollback.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/deploy.yml",
    ".github/workflows/security.yml",
]
ADRS = [
    "001-trailer-record",
    "002-line-identity",
    "003-conflict-quarantine",
    "004-money-paise",
    "005-sqlite-database",
    "006-dagster-thin-orchestrator",
    "007-store-day-state-machine",
    "008-versioned-publication",
    "009-load-valid-rows-of-incomplete-files",
    "010-claude-explainer-boundaries",
    "011-restate-affected-store-days",
    "012-map-first-ui",
]
CLAUDE_PHRASES = [
    "integer paise",
    "key_conflict",
    "Clock",
    "scenario",
    "Only the core pipeline writes",
    "Never edit an Alembic migration",
    "ships with tests",
    "local `.env`",
    "Never force-push or merge a PR",
    "plan mode",
    "Architecture and boundaries",
    "Database and migration",
    "Security",
    "Git and pull requests",
    "Documentation",
    "Agent execution workflow",
]
REQUIRED_DENY = [
    "Read(./secrets/**)",
    "Read(./truth/**)",
    "Bash(git push --force *)",
    "Bash(gh pr merge *)",
    "Bash(git push origin master*)",
]
MAKE_TARGETS = [
    "setup",
    "db-init",
    "db-reset",
    "fmt",
    "lint",
    "typecheck",
    "test",
    "test-int",
    "scenarios",
    "chaos",
    "eval-report",
    "validate",
    "start",
    "rollback",
    "verify",
    "security",
]
HOOK_EVENTS = {
    "PreToolUse",
    "PostToolUse",
    "Stop",
    "SessionStart",
    "UserPromptSubmit",
    "SubagentStop",
    "Notification",
    "PreCompact",
    "SessionEnd",
}


def structure() -> None:
    for rel in REQUIRED_PATHS:
        check((ROOT / rel).exists(), f"missing path: {rel}")


def claude_md() -> None:
    body = text("CLAUDE.md")
    for ph in CLAUDE_PHRASES:
        check(ph in body, f"CLAUDE.md missing required content: {ph!r}")
    check(
        len(re.findall(r"^\d+\. \*\*", body, re.M)) >= 10,
        "CLAUDE.md should list 10 non-negotiables",
    )


def docs() -> None:
    for a in ADRS:
        body = text(f"docs/adr/{a}.md")
        check(bool(body), f"missing ADR {a}")
        for sec in ("Decision", "Alternatives", "Consequences"):
            check(sec in body, f"ADR {a} missing section {sec}")
    plan = text("docs/task-plan.md")
    for i in range(1, 31):
        check(re.search(rf"\bT{i:02d}\b", plan) is not None, f"task-plan missing T{i:02d}")
    brd = text("docs/brd.md")
    for i in range(1, 18):
        check(f"FR{i:02d}" in brd, f"brd missing FR{i:02d}")
    ev = text("docs/evaluation-report.md")
    for i in range(1, 26):
        check(f"S{i:02d}" in ev, f"evaluation-report missing S{i:02d}")
    od = text("docs/open-decisions.md")
    for i in range(1, 8):
        check(f"OD-{i}" in od, f"open-decisions missing OD-{i}")
    design = text("docs/design.md")
    for a in ADRS:
        check(a in design, f"design.md ADR index missing {a}")


def settings() -> None:
    raw = text(".claude/settings.json")
    try:
        cfg = json.loads(raw)
    except json.JSONDecodeError as exc:
        check(False, f"settings.json invalid JSON: {exc}")
        return
    perms = cfg.get("permissions", {})
    deny = perms.get("deny", [])
    for rule in REQUIRED_DENY:
        check(rule in deny, f"settings.json deny missing {rule}")
    check(perms.get("defaultMode") == "plan", "settings.json defaultMode should be 'plan'")
    hooks = cfg.get("hooks", {})
    for ev in hooks:
        check(ev in HOOK_EVENTS, f"unknown hook event {ev}")
    for ev in ("PreToolUse", "PostToolUse", "Stop"):
        check(ev in hooks, f"settings.json missing {ev} hooks")
    for ev, groups in hooks.items():
        for g in groups:
            for h in g.get("hooks", []):
                cmd = h.get("command", "")
                m = re.search(r"\.claude/hooks/([\w.]+)", cmd)
                check(
                    m is not None and (ROOT / ".claude/hooks" / m.group(1)).exists(),
                    f"{ev}: hook target missing in {cmd!r}",
                )
    flat = json.dumps(hooks)
    for needed in (
        "guard_secrets",
        "guard_migrations",
        "guard_bash",
        "post_edit_lint",
        "stop_tests",
    ):
        check(needed in flat, f"hook not wired: {needed}")


def skills() -> None:
    for s in ("add-scenario", "new-adr", "db-migration", "review-pr"):
        body = text(f".claude/skills/{s}/SKILL.md")
        check(
            body.startswith("---") and f"name: {s}" in body and "description:" in body,
            f"skill {s}: bad frontmatter",
        )
        check("Validation criteria" in body, f"skill {s}: missing validation criteria")
    check(any((ROOT / ".claude/commands").glob("*.md")), "no slash commands")


def makefile() -> None:
    body = text("Makefile")
    for t in MAKE_TARGETS:
        check(
            re.search(rf"^{re.escape(t)}:", body, re.M) is not None, f"Makefile missing target {t}"
        )
    for i, line in enumerate(body.splitlines(), 1):
        if line.startswith("    ") and not line.startswith("        "):
            if i > 1 and body.splitlines()[i - 2].rstrip().endswith("\\"):
                continue
            check(False, f"Makefile:{i}: recipe indented with spaces, tabs required")


def workflows() -> None:
    try:
        import yaml
    except ImportError:
        print(
            "validate_foundation: WARNING pyyaml missing, workflow YAML not parsed", file=sys.stderr
        )
        return
    for f in [
        *sorted((ROOT / ".github/workflows").glob("*.yml")),
        ROOT / ".pre-commit-config.yaml",
    ]:
        try:
            doc = yaml.safe_load(f.read_text(encoding="utf-8"))
            check(isinstance(doc, dict), f"{f.name}: not a mapping")
        except yaml.YAMLError as exc:
            check(False, f"{f.name}: invalid YAML: {exc}")
    ci = text(".github/workflows/ci.yml")
    for job in ("lint-types", "unit", "integration", "scenarios", "chaos"):
        check(f"  {job}:" in ci, f"ci.yml missing job {job}")
    sec = text(".github/workflows/security.yml")
    for tool in ("bandit", "pip-audit", "npm audit", "gitleaks", "trivy"):
        check(tool in sec, f"security.yml missing {tool}")


def links() -> None:
    files = [ROOT / "README.md", ROOT / "CLAUDE.md", *sorted((ROOT / "docs").rglob("*.md"))]
    for f in files:
        for m in re.finditer(r"\]\(([^)#\s]+)(#[^)]*)?\)", f.read_text(encoding="utf-8")):
            target = m.group(1)
            if re.match(r"^(https?:|mailto:)", target):
                continue
            check((f.parent / target).exists(), f"broken link in {f.relative_to(ROOT)}: {target}")


def secrets() -> None:
    for p in ROOT.glob(".env*"):
        check(p.name == ".env.example" or p.name == ".env", f"unexpected env file {p.name}")
    check(not (ROOT / "truth").exists() or (ROOT / "truth").is_dir(), "truth/ misuse")
    pat = re.compile(
        r"(sk-ant-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----)"
    )
    for f in ROOT.rglob("*"):
        if (
            f.is_file()
            and ".venv" not in f.parts
            and "node_modules" not in f.parts
            and ".git" not in f.parts
            and f.suffix
            in {
                ".py",
                ".md",
                ".yml",
                ".yaml",
                ".json",
                ".toml",
                ".sh",
                ".ts",
                ".tsx",
                ".sql",
                ".example",
            }
        ):
            check(
                pat.search(f.read_text(encoding="utf-8", errors="ignore")) is None,
                f"secret-like string in {f.relative_to(ROOT)}",
            )


def main() -> int:
    for fn in (structure, claude_md, docs, settings, skills, makefile, workflows, links, secrets):
        fn()
    if errors:
        print(f"validate_foundation: {len(errors)} problem(s) in {checks} checks", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"validate_foundation: OK ({checks} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
