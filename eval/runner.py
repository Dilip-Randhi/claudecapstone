"""Scenario runner (T09). FOUNDATION STUB.

Foundation-phase behaviour: report how many scenario fixtures exist and exit 0. THE GATE IS
VACUOUS until T09. T09 acceptance MUST make this exit non-zero when fewer than S01-S25 exist
or any scenario fails (docs/task-plan.md, Foundation notes).
"""

from __future__ import annotations

import sys
from pathlib import Path

SCENARIO_DIR = Path(__file__).parent / "scenarios"


def main() -> int:
    found = sorted(SCENARIO_DIR.glob("S[0-9][0-9]_*.yaml"))
    print(
        f"[scenarios] {len(found)}/25 scenario fixtures defined. NOT IMPLEMENTED: gate is vacuous until T09."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
