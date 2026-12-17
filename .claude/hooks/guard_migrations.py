"""PreToolUse: block edits to Alembic migrations that are already merged to main (CLAUDE.md).

A migration under db/migrations/versions/ is "merged" when it exists on origin/main or main. When
neither ref exists (fresh repo) it falls back to "tracked in HEAD"; with no git at all, existing
files are treated as merged (fail closed). NEW files are always allowed: create a new revision.
"""

from __future__ import annotations

from pathlib import Path

from _common import (
    MIGRATIONS_DIR,
    block,
    git,
    load_event,
    project_dir,
    rel_to_project,
    split_commands,
)

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_ONLY = {
    "cat",
    "ls",
    "head",
    "tail",
    "grep",
    "rg",
    "diff",
    "wc",
    "less",
    "more",
    "file",
    "stat",
    "type",
    "sha256sum",
    "alembic",
    "find",
}


def in_migrations(rel: str) -> bool:
    return rel.startswith(MIGRATIONS_DIR + "/") and not rel.endswith("/.gitkeep")


def is_merged(rel: str) -> bool:
    probe = git("rev-parse", "--is-inside-work-tree")
    if probe is None or probe.returncode != 0:
        return (
            project_dir() / rel
        ).exists()  # no git: cannot prove it is new -> protect if present
    have_ref = False
    for ref in ("origin/main", "main"):
        verified = git("rev-parse", "--verify", "-q", ref)
        if verified is None or verified.returncode != 0:
            continue
        have_ref = True
        found = git("cat-file", "-e", f"{ref}:{rel}")
        if found is not None and found.returncode == 0:
            return True
    if have_ref:
        return False
    tracked = git("ls-files", "--error-unmatch", rel)
    return tracked is not None and tracked.returncode == 0


def check(rel: str, via: str) -> None:
    if in_migrations(rel) and is_merged(rel):
        block(
            f"{via} would modify merged migration {rel}. Never edit a migration that is on main: "
            "create a NEW revision (expand/contract). Use the db-migration skill."
        )


def main() -> None:
    event = load_event()
    tool = event.get("tool_name", "")
    tin = event.get("tool_input") or {}
    if tool in FILE_TOOLS:
        raw = tin.get("file_path") or tin.get("notebook_path") or ""
        if raw:
            check(rel_to_project(str(raw)), tool)
    elif tool == "Bash":
        command = str(tin.get("command", ""))
        for toks in split_commands(command):
            first = Path(toks[0]).name.lower()
            writes = first not in READ_ONLY or ">" in toks or any(t.startswith(">") for t in toks)
            if not writes and not (
                first == "git"
                and len(toks) > 1
                and toks[1] in {"checkout", "restore", "rm", "mv", "reset", "stash", "clean"}
            ):
                continue
            for tok in toks[1:]:
                rel = rel_to_project(tok.lstrip(">"))
                if MIGRATIONS_DIR in rel:
                    rel = rel[rel.index(MIGRATIONS_DIR) :]
                    check(rel, f"`{first}`")


if __name__ == "__main__":
    main()
