import pytest

from posrecon.cli import COMMANDS, build_parser, main


def test_cli_lists_planned_subcommands() -> None:
    assert COMMANDS == ("ingest", "backfill", "finalise", "invariants")


def test_cli_stub_exits_nonzero() -> None:
    assert main(["ingest"]) == 2


def test_cli_requires_subcommand() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args([])
