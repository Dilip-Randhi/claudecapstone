"""Expand-only migration lint (db-migration skill, CI). Standard library only.

Flags destructive or tightening operations inside upgrade(): drop/rename/alter-column/truncate/delete,
SET NOT NULL, type changes. A genuine CONTRACT release must carry a line:
    # contract-release: <reason / ADR id>
Usage: check_migration_expand_only.py [files...]   (default: every file in db/migrations/versions)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "db" / "migrations" / "versions"
FORBIDDEN = re.compile(
    r"op\.(drop_\w+|alter_column|rename_table|execute_if)|"
    r"\b(DROP\s+(TABLE|COLUMN|INDEX|SCHEMA|TYPE|CONSTRAINT|FUNCTION|VIEW)|RENAME\s+(TO|COLUMN)|"
    r"ALTER\s+COLUMN|SET\s+NOT\s+NULL|ALTER\s+TYPE|TRUNCATE|DELETE\s+FROM)\b",
    re.I,
)


def upgrade_body(text: str) -> str:
    m = re.search(r"def upgrade\(\)[^\n]*:\n(.*?)(?=\ndef downgrade\(|\Z)", text, re.S)
    return m.group(1) if m else ""


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(VERSIONS.glob("*.py"))
    bad = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        if re.search(r"^\s*#\s*contract-release:\s*\S+", text, re.M):
            continue
        for line in upgrade_body(text).splitlines():
            if line.strip().startswith("#"):
                continue
            if FORBIDDEN.search(line):
                print(f"{f}: upgrade(): non-expand operation: {line.strip()}", file=sys.stderr)
                bad += 1
    if bad:
        print(
            "Migrations must be expand-only (add tables/columns/indexes). See db-migration skill.",
            file=sys.stderr,
        )
        return 1
    print(f"check_migration_expand_only: OK ({len(files)} file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
