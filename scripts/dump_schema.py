"""Print the schema of a freshly migrated SQLite database (make schema-docs). Standard library + posrecon."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from posrecon.db.engine import create_db_engine
from posrecon.db.init import init_database
from posrecon.db.roles import DbRole


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "schema.db"
        init_database(path)
        engine = create_db_engine(path, DbRole.READONLY)
        with engine.connect() as conn:
            for name, sql in conn.exec_driver_sql(
                "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type DESC, name"
            ):
                sys.stdout.write(f"-- {name}\n{sql};\n\n")
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
