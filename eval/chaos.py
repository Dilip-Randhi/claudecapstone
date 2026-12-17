"""Chaos mix + scorecard (T23). FOUNDATION STUB: the chaos gate is vacuous until T23."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chaos")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    print(f"[chaos] seed={args.seed}: NOT IMPLEMENTED (T23). Gate is vacuous until then.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
