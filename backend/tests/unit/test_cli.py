from pathlib import Path

import pytest

from posrecon.cli import COMMANDS, build_parser, main


def test_cli_lists_planned_subcommands() -> None:
    assert COMMANDS == ("ingest", "backfill", "finalise", "invariants")


def test_cli_stub_exits_nonzero() -> None:
    assert main(["ingest"]) == 2


def test_cli_requires_subcommand() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_cli_finalise_and_invariants_run_against_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from posrecon.db.init import init_database

    db = tmp_path / "cli.db"
    init_database(db)
    monkeypatch.setenv("DATABASE_PATH", str(db))
    assert main(["finalise"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["evaluated"] == 0 and report["overdue"] == [] and report["finalised"] == []
    assert main(["invariants"]) == 0
    assert json.loads(capsys.readouterr().out) == {"violations": 0}
