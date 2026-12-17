import pytest
from conftest import git, run_hook


def bash(cmd: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


@pytest.mark.parametrize(
    "cmd",
    [
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin +task/T01",
        "git push --force origin task/T01",
        "git push -f origin task/T01",
        "git push --force-with-lease origin task/T01",
        "git push --no-verify origin task/T01",
        "git push origin task/T01 && git push origin master",
        "gh pr merge 12 --squash",
        "gh api -X PUT repos/o/r/pulls/12/merge",
        "gh workflow disable ci.yml",
        "terraform apply",
        "az vm restart -n x",
        "ssh deploy@host",
        "kubectl delete pod x",
        "make deploy",
        "make rollback TAG=abc",
        "docker compose -f deploy/compose.nonprod.yml up -d",
        "git commit --no-verify -m x",
        "SKIP=gitleaks git commit -m x",
        "sed -i s/a/b/ .github/workflows/ci.yml",
        "rm .github/workflows/security.yml",
        "echo x >> .github/workflows/ci.yml",
    ],
)
def test_forbidden_commands_blocked(cmd: str) -> None:
    r = run_hook("guard_bash.py", bash(cmd))
    assert r.returncode == 2, r.stdout + r.stderr


@pytest.mark.parametrize(
    "cmd",
    [
        "git push origin task/T08-merge-sql",
        "git push -u origin task/T08-merge-sql",
        "git push --follow-tags origin task/T08",
        "gh pr create --fill",
        "gh pr view 3",
        "gh pr checks 3",
        "git status && git diff",
        "cat .github/workflows/ci.yml",
        "docker run --rm -v /repo:/repo lint /repo/.github/workflows/ci.yml",
        "make lint typecheck test scenarios",
        "docker compose -f deploy/docker-compose.yml up -d",
        "git commit -m 'refactor merge'",
    ],
)
def test_allowed_commands_pass(cmd: str) -> None:
    r = run_hook("guard_bash.py", bash(cmd))
    assert r.returncode == 0, r.stderr


def test_bare_push_blocked_on_main_allowed_on_branch(repo_on_main) -> None:
    assert run_hook("guard_bash.py", bash("git push"), repo_on_main).returncode == 2
    git(repo_on_main, "checkout", "-b", "task/T01-x")
    assert run_hook("guard_bash.py", bash("git push"), repo_on_main).returncode == 0


def test_non_bash_tools_ignored() -> None:
    assert (
        run_hook(
            "guard_bash.py", {"tool_name": "Read", "tool_input": {"file_path": "x"}}
        ).returncode
        == 0
    )
