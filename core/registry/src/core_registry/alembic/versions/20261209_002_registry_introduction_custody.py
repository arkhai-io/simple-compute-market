"""Introduction custody's tables, from custody's own statements.

The registry holds the contacts its RFQ introductions reveal, and the contact a
respondent commits before it is selected, in introduction custody. Custody owns
its schema in every dialect it supports -- the tables and the triggers that make
redaction one-way -- so this revision runs custody's statements for the
database's dialect and restates none of them; a dialect custody does not support
fails the revision, naming the ones it does.

Revision ID: 20261209_002_registry_introduction_custody
Revises: 20261209_001_registry_rfqs
"""

from alembic import op
from market_introduction_custody import schema_statements

revision = "20261209_002_registry_introduction_custody"
down_revision = "20261209_001_registry_rfqs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for statement in schema_statements(bind.dialect.name):
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    # Dropping custody's tables would discard every contact it holds and the
    # record of every redaction, which would let a redacted introduction be
    # revealed again.
    raise NotImplementedError("introduction custody's schema is not downgraded; restore a backup instead")
