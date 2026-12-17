"""posrecon command line: ``posrecon ingest | backfill | finalise | invariants``.

STUB: subcommands are wired as the owning tasks land (T14 ingest, T16 backfill, T13 finalise,
T12 invariants). The CLI is the composition root, so it may construct ``SystemClock``.
"""

from __future__ import annotations

import argparse
import sys

COMMANDS = ("ingest", "backfill", "finalise", "invariants")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="posrecon", description="POS Feed Reconciliation Pipeline"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        sub.add_parser(name, help=f"{name} (not implemented yet)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(f"posrecon {args.command}: not implemented yet (see docs/task-plan.md)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
