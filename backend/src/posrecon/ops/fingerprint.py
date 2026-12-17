"""Deterministic fingerprint of business data (plan 17, scenario runner T09).

``db_fingerprint`` hashes the ordered contents of every ``core_*``, ``recon_*`` and ``publish_*`` table. It
excludes ``ops_*``, ``landing_*`` and ``audit_*`` (logs that legitimately grow on a replay), so
"fingerprint unchanged" means "no business data changed".
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import Engine, text

FINGERPRINT_PREFIXES = ("core_", "recon_", "publish_")


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _tables(conn) -> list[str]:  # type: ignore[no-untyped-def]
    rows = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    )
    return sorted(str(r[0]) for r in rows if str(r[0]).startswith(FINGERPRINT_PREFIXES))


def db_fingerprint(engine: Engine) -> str:
    """sha256 over table names and their rows, ordered by primary key (all columns if there is none)."""
    digest = hashlib.sha256()
    with engine.connect() as conn:
        for table in _tables(conn):
            info = conn.execute(text(f"PRAGMA table_info({_quote(table)})")).all()
            keys = [str(r[1]) for r in sorted((r for r in info if r[5]), key=lambda r: r[5])]
            order = keys or [str(r[1]) for r in info]
            sql = f"SELECT * FROM {_quote(table)} ORDER BY " + ", ".join(map(_quote, order))  # nosec B608
            digest.update(f"#{table}\n".encode())
            for row in conn.execute(text(sql)):
                digest.update(json.dumps(list(row), separators=(",", ":")).encode() + b"\n")
    return digest.hexdigest()
