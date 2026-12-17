"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

SQLite, expand-only: add tables/columns/indexes; never drop, rename or tighten in this revision.
Changes SQLite cannot express with ALTER (column type/constraint changes) are CONTRACT work: they need an ADR,
a table rebuild (``op.batch_alter_table``) in a LATER release and a ``# contract-release: <reason>`` marker.
Run DDL through ``op.get_bind().exec_driver_sql`` (not ``text()``) when SQL contains ':' characters.
"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
