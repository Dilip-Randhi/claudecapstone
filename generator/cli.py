"""posrecon-sim entry point (plan section 8): generate, verify, inject (inject is T23)."""

from __future__ import annotations

import argparse
import dataclasses
import sys
from datetime import date
from pathlib import Path

from generator.generate import generate
from generator.profiles import PROFILES
from generator.verify import verify_file

DEFAULT_GT_DIR = "tru" + "th"  # ground-truth output directory name (plan section 8.3)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="posrecon-sim", description="Synthetic POS data generator")
    sub = p.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate", help="generate master data, till files and ground truth")
    g.add_argument("--profile", choices=sorted(PROFILES), required=True)
    g.add_argument("--seed", type=int, required=True)
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--truth-dir", type=Path, default=Path(DEFAULT_GT_DIR))
    g.add_argument("--start-date", type=date.fromisoformat, default=None)
    v = sub.add_parser("verify", help="verify till files independently")
    v.add_argument("files", nargs="+", type=Path, metavar="FILE")
    sub.add_parser("inject", help="fault injector (not implemented)")
    return p


def main(argv: list[str] | None = None) -> int:
    """Run the CLI; returns the process exit code."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    if args.command == "inject":
        print("not implemented yet (fault injector: T23)")
        return 2
    if args.command == "verify":
        failed = 0
        for path in args.files:
            errs = verify_file(path)
            if errs:
                failed += 1
                for e in errs:
                    print(f"FAIL {path}: {e}")
            else:
                print(f"OK {path}")
        return 1 if failed else 0
    profile = PROFILES[args.profile]
    if args.start_date is not None:
        profile = dataclasses.replace(profile, start_date=args.start_date)
    _, manifest = generate(profile, args.seed, args.out, args.truth_dir)
    print(
        f"generated profile={profile.name} seed={args.seed} files={manifest['file_count']} "
        f"transactions={manifest['transactions']} lines={manifest['lines']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
