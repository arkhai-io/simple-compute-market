"""RFQ search values, and the declaration they were built under.

``rfq_search_values`` holds, for each path the RFQ declaration's filters read,
the values the filter evaluator's path resolution yields from an RFQ's published
body, each in the column its filter's value type compares it in: text, a binary64
number, or a naive UTC instant. The schema names no field and no domain, so a new
requirement, field or listing schema adds rows, never columns; and it names no
declaration, since a registry serves one. A value here is derived from the
filter evaluator's reading and never decides a match.

Text is indexed by ``text_key``, the SHA-256 of the text's UTF-8 bytes in hex,
not by the text itself: a PostgreSQL B-tree entry holds about 2.7 KB, and a text
value a listing schema admits has no bound, so an index on the text would refuse
a long value's row.

``rfq_search_state`` is one row, seeded here, naming the declaration ETag the
rows were built under, null until they are first built. No revision can build
them: the migration command reads only the database location and log level,
never the filter specification the declaration derives from, so the registry
builds them itself whenever the ETag differs from its current declaration's.

Times are naive UTC, as the registry's RFQ tables store them.

Revision ID: 20261213_001_registry_rfq_search_values
Revises: 20261209_002_registry_introduction_custody
"""

from alembic import op
import sqlalchemy as sa

revision = "20261213_001_registry_rfq_search_values"
down_revision = "20261209_002_registry_introduction_custody"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rfq_search_values",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # No cascade is declared: the registry's SQLite connections enforce no
        # foreign key, so the purge deletes an RFQ's values itself.
        sa.Column("rfq_id", sa.String(64), sa.ForeignKey("rfqs.rfq_id"), nullable=False),
        sa.Column("path", sa.String(256), nullable=False),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("text_key", sa.String(64), nullable=True),
        sa.Column("number_value", sa.Double(), nullable=True),
        sa.Column("instant_value", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_rfq_search_values_text", "rfq_search_values", ["path", "text_key"])
    op.create_index("idx_rfq_search_values_number", "rfq_search_values", ["path", "number_value"])
    op.create_index("idx_rfq_search_values_instant", "rfq_search_values", ["path", "instant_value"])
    op.create_index("idx_rfq_search_values_rfq_id", "rfq_search_values", ["rfq_id"])
    state = op.create_table(
        "rfq_search_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("declaration_etag", sa.String(64), nullable=True),
    )
    op.bulk_insert(state, [{"id": 1, "declaration_etag": None}])


def downgrade() -> None:
    # An older image refuses this schema as ahead, so a rollback restores the
    # backup taken before the upgrade, as every revision after the RFQ schema's
    # does.
    raise NotImplementedError("the RFQ search values are not downgraded; restore a backup instead")
