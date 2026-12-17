"""PreToolUse (Bash): enforce the git / infrastructure / CI parts of the agent boundary (plan 16.6).

Blocks: force pushes, `gh pr merge` / merge API calls,
infrastructure CLIs (cloud, ssh, terraform, kubectl...), deploy/rollback make targets and the
non-prod compose file, bypassing hooks (--no-verify, SKIP=), and shell writes to .github/workflows.
Heuristic by nature: settings.json permission rules are the first layer, this hook the second.
"""

from __future__ import annotations

from pathlib import Path

from _common import WORKFLOWS_DIR, block, git, load_event, rel_to_project, split_commands

INFRA = {
    "terraform",
    "tofu",
    "pulumi",
    "az",
    "aws",
    "gcloud",
    "kubectl",
    "helm",
    "ssh",
    "scp",
    "sftp",
    "ansible",
    "ansible-playbook",
    "doctl",
    "eksctl",
}
FORCE = {"--force", "-f", "--force-with-lease", "--mirror"}
# Pushing to main is ALLOWED (human decision 2026-12-17: single-branch workflow, no PRs).
# Force pushes, PR merges and infrastructure changes stay blocked.
MAIN: set[str] = {"master"}
WRITE_VERBS = {
    "rm",
    "mv",
    "cp",
    "sed",
    "tee",
    "touch",
    "truncate",
    "chmod",
    "perl",
    "install",
    "ln",
    "dd",
    "del",
    "erase",
    "move",
    "copy",
    "ren",
    "rename",
    "python",
    "python3",
    "node",
}


def current_branch() -> str:
    r = git("rev-parse", "--abbrev-ref", "HEAD")
    return r.stdout.strip() if r is not None and r.returncode == 0 else ""


def check_push(toks: list[str]) -> None:
    args = toks[2:]
    flags = [a for a in args if a.startswith("-")]
    if any(
        f in FORCE or f.startswith("--force") or (not f.startswith("--") and "f" in f[1:])
        for f in flags
    ):
        block("force push is not allowed.")
    if "--no-verify" in flags:
        block("git push --no-verify bypasses hooks and is not allowed.")
    positional = [a for a in args if not a.startswith("-")]
    refspecs = positional[1:] if positional else []
    for spec in refspecs:
        if spec.startswith("+"):
            block("force refspec (+) is not allowed.")
        dest = spec.split(":")[-1].removeprefix("refs/heads/")
        if dest in MAIN or spec in MAIN:
            block("pushing to main is not allowed. Push a feature branch and open a PR.")
    if not refspecs and current_branch() in MAIN:
        block("current branch is main: a bare `git push` would push main. Create a feature branch.")


def main() -> None:
    event = load_event()
    if event.get("tool_name") != "Bash":
        return
    command = str((event.get("tool_input") or {}).get("command", ""))
    if "SKIP=" in command:
        block("SKIP=... bypasses pre-commit hooks and is not allowed.")
    for toks in split_commands(command):
        first = Path(toks[0]).name.lower().removesuffix(".exe")
        if first in INFRA:
            block(f"`{first}` touches infrastructure; the agent must not modify any environment.")
        if first == "git" and len(toks) > 1:
            sub = toks[1]
            if sub == "push":
                check_push(toks)
            if sub in {"commit", "merge", "rebase", "am", "cherry-pick"} and (
                "--no-verify" in toks or "--no-gpg-sign" in toks
            ):
                block("bypassing hooks/signing (--no-verify, --no-gpg-sign) is not allowed.")
        if first == "gh":
            joined = " ".join(toks[1:])
            if toks[1:3] == ["pr", "merge"] or ("api" in toks[1:2] and "merge" in joined):
                block("merging PRs is a human action; the agent must not merge.")
            if toks[1:2] == ["workflow"] and any(t in toks for t in ("disable", "run")):
                block("the agent must not disable or trigger workflows (CI gates / deploy).")
        if first == "make" and any(t in {"deploy", "rollback"} for t in toks[1:]):
            block("make deploy/rollback act on the non-prod environment; humans only.")
        if first == "docker" and any("nonprod" in t for t in toks):
            block("compose.nonprod.yml targets the non-prod environment; humans only.")
        writes = first in WRITE_VERBS or any(">" in t for t in toks)
        if writes:
            for tok in toks[1:]:
                rel = rel_to_project(tok.lstrip(">"))
                if WORKFLOWS_DIR in rel and first != "git":
                    block(
                        f"shell write to {WORKFLOWS_DIR}: CI gates change only via a human-reviewed "
                        "PR from a named owner (use the Edit tool so the permission prompt applies)."
                    )


if __name__ == "__main__":
    main()
