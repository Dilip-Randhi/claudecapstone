import importlib.util

import pytest
from conftest import git, run_hook

HAS_RUFF = (
    importlib.util.find_spec("ruff") is not None
    or importlib.util.find_spec("ruff.__main__") is not None
)


@pytest.mark.skipif(not HAS_RUFF, reason="ruff not installed")
def test_post_edit_lint_reports_problems_and_accepts_clean(tmp_path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("import os\nx=1\n")
    r = run_hook(
        "post_edit_lint.py", {"tool_name": "Edit", "tool_input": {"file_path": str(bad)}}, tmp_path
    )
    assert r.returncode == 2
    assert "F401" in r.stderr
    good = tmp_path / "good.py"
    good.write_text("x = 1\n")
    r = run_hook(
        "post_edit_lint.py",
        {"tool_name": "Write", "tool_input": {"file_path": str(good)}},
        tmp_path,
    )
    assert r.returncode == 0, r.stderr


def test_post_edit_lint_ignores_missing_and_non_python(tmp_path) -> None:
    ev = {"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / "nope.py")}}
    assert run_hook("post_edit_lint.py", ev, tmp_path).returncode == 0
    md = tmp_path / "a.md"
    md.write_text("# hi\n")
    ev = {"tool_name": "Edit", "tool_input": {"file_path": str(md)}}
    assert run_hook("post_edit_lint.py", ev, tmp_path).returncode == 0


def _project_with_test(tmp_path, body: str):
    git(tmp_path, "init", "-b", "main")
    t = tmp_path / "backend" / "tests" / "unit"
    t.mkdir(parents=True)
    (t / "test_x.py").write_text(body)
    return tmp_path


def test_stop_blocks_on_failing_tests(tmp_path) -> None:
    p = _project_with_test(tmp_path, "def test_x():\n    assert False\n")
    r = run_hook("stop_tests.py", {"hook_event_name": "Stop"}, p)
    assert r.returncode == 2
    assert "Do NOT declare the task complete" in r.stderr


def test_stop_allows_passing_tests_and_never_loops(tmp_path) -> None:
    p = _project_with_test(tmp_path, "def test_x():\n    assert True\n")
    assert run_hook("stop_tests.py", {"hook_event_name": "Stop"}, p).returncode == 0
    (p / "backend" / "tests" / "unit" / "test_x.py").write_text("def test_x():\n    assert False\n")
    r = run_hook("stop_tests.py", {"hook_event_name": "Stop", "stop_hook_active": True}, p)
    assert r.returncode == 0


def test_stop_does_nothing_when_nothing_changed(tmp_path) -> None:
    git(tmp_path, "init", "-b", "main")
    assert run_hook("stop_tests.py", {"hook_event_name": "Stop"}, tmp_path).returncode == 0
