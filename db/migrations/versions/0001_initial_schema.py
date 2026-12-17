"""initial schema: translation of plan Appendix A to SQLite

Revision ID: 0001
Revises:
Create Date: 2026-12-17

Executes db/migrations/sql/0001_initial_schema.sql statement by statement inside the migration transaction.
"""

from __future__ import annotations

import re
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "0001_initial_schema.sql"

# ';' at end of line followed (after blank lines) by a comment, CREATE or end of file ends a statement.
# A ';' inside a trigger body is followed by END, so it does not split.
_SPLIT = re.compile(r";[ \t]*\n(?=\s*(?:--|CREATE\b|\Z))")

DROP_ORDER = [
    ("VIEW", "ops_v_store_day_freshness"),
    ("VIEW", "publish_v_store_day_current"),
    ("TABLE", "audit_user_action"),
    ("TABLE", "ops_explainer_cache"),
    ("TABLE", "ops_alert"),
    ("TABLE", "ops_backfill_checkpoint"),
    ("TABLE", "ops_backfill"),
    ("TABLE", "ops_command"),
    ("TABLE", "ops_pipeline_run"),
    ("TABLE", "publish_figure_lineage"),
    ("TABLE", "publish_restatement"),
    ("TABLE", "publish_store_day_sales"),
    ("TABLE", "recon_quarantine_case"),
    ("TABLE", "recon_state_transition"),
    ("TABLE", "recon_check_result"),
    ("TABLE", "recon_store_day_state"),
    ("TABLE", "core_txn_line_history"),
    ("TABLE", "core_key_conflict"),
    ("TABLE", "core_till_trailer"),
    ("TABLE", "core_txn_payment"),
    ("TABLE", "core_txn_line"),
    ("TABLE", "landing_rejected_row"),
    ("TABLE", "landing_file_receipt"),
    ("TABLE", "landing_source_file"),
    ("TABLE", "ref_till_closure"),
    ("TABLE", "ref_store_closure"),
    ("TABLE", "ref_till"),
    ("TABLE", "ref_store"),
]


def statements() -> list[str]:
    out = []
    for chunk in _SPLIT.split(SQL_FILE.read_text(encoding="utf-8")):
        body = "\n".join(line for line in chunk.splitlines() if not line.strip().startswith("--")).strip()
        if body:
            out.append(chunk.strip().rstrip(";"))
    return out


def upgrade() -> None:
    conn = op.get_bind()
    for stmt in statements():
        conn.exec_driver_sql(stmt)


def downgrade() -> None:
    conn = op.get_bind()
    for kind, name in DROP_ORDER:  # dropping a table also drops its indexes and triggers
        conn.exec_driver_sql(f"DROP {kind} IF EXISTS {name}")
