from conftest import git, run_hook

MIG = "db/migrations/versions"


def edit(path: str) -> dict:
    return {"tool_name": "Edit", "tool_input": {"file_path": path}}


def bash(cmd: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


def test_editing_merged_migration_is_blocked(repo_on_main) -> None:
    r = run_hook("guard_migrations.py", edit(f"{MIG}/0001_init.py"), repo_on_main)
    assert r.returncode == 2
    assert "NEW revision" in r.stderr


def test_absolute_path_to_merged_migration_is_blocked(repo_on_main) -> None:
    r = run_hook(
        "guard_migrations.py", edit(str(repo_on_main / MIG / "0001_init.py")), repo_on_main
    )
    assert r.returncode == 2


def test_new_migration_is_allowed(repo_on_main) -> None:
    r = run_hook("guard_migrations.py", edit(f"{MIG}/0002_add_col.py"), repo_on_main)
    assert r.returncode == 0, r.stderr


def test_migration_added_on_feature_branch_is_still_editable(repo_on_main) -> None:
    git(repo_on_main, "checkout", "-b", "task/T03-x")
    (repo_on_main / MIG / "0002_new.py").write_text("# wip\n")
    git(repo_on_main, "add", "-A")
    git(repo_on_main, "commit", "-m", "wip")
    r = run_hook("guard_migrations.py", edit(f"{MIG}/0002_new.py"), repo_on_main)
    assert r.returncode == 0, r.stderr  # not on main yet, so not "merged"
    r = run_hook("guard_migrations.py", edit(f"{MIG}/0001_init.py"), repo_on_main)
    assert r.returncode == 2


def test_bash_writes_to_merged_migration_are_blocked(repo_on_main) -> None:
    for cmd in (
        f"sed -i s/a/b/ {MIG}/0001_init.py",
        f"rm {MIG}/0001_init.py",
        f"echo x >> {MIG}/0001_init.py",
        f"git checkout -- {MIG}/0001_init.py",
    ):
        assert run_hook("guard_migrations.py", bash(cmd), repo_on_main).returncode == 2, cmd


def test_bash_reads_and_alembic_are_allowed(repo_on_main) -> None:
    for cmd in (f"cat {MIG}/0001_init.py", "uv run alembic revision -m add_col", f"ls {MIG}"):
        assert run_hook("guard_migrations.py", bash(cmd), repo_on_main).returncode == 0, cmd


def test_no_git_fails_closed_for_existing_files(tmp_path) -> None:
    mig = tmp_path / MIG
    mig.mkdir(parents=True)
    (mig / "0001_init.py").write_text("x\n")
    assert run_hook("guard_migrations.py", edit(f"{MIG}/0001_init.py"), tmp_path).returncode == 2
    assert run_hook("guard_migrations.py", edit(f"{MIG}/0002_new.py"), tmp_path).returncode == 0


def test_other_files_unaffected(repo_on_main) -> None:
    assert (
        run_hook("guard_migrations.py", edit("src/posrecon/clock.py"), repo_on_main).returncode == 0
    )
