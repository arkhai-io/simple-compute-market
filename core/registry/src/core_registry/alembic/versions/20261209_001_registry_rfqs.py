"""The RFQ schema: requests for compute, their responses, and the records kept of them.

``rfqs`` holds each RFQ: its owner's principal, the create's body verbatim as
text -- the RFQ's only copy, kept as text because a JSON column may reformat the
bytes the owner's signature covers -- its deadline and the latest it may move to,
its version, and when it was closed or taken down. ``rfq_principal_locks`` is a
fixed set of lock stripes, seeded here and never grown: a write locks the stripe
its principal hashes to before counting that principal's open RFQs or pending
responses, so a cap holds when two writes of one principal race, and the table
holds no principal. ``rfq_responses`` holds each
response to an RFQ; a partial unique index keeps one pending response per
respondent and RFQ. ``rfq_write_records`` keeps each create's request record, and
``rfq_consent_records`` the registry's record of each consenting response and
selection. No table holds a contact: contacts live in introduction custody.

Times are naive UTC, as the registry's other tables store them.

Revision ID: 20261209_001_registry_rfqs
Revises: 20261127_001_registry_replay_table
"""

from alembic import op
import sqlalchemy as sa

revision = "20261209_001_registry_rfqs"
down_revision = "20261127_001_registry_replay_table"
branch_labels = None
depends_on = None

#: How many lock stripes ``rfq_principal_locks`` holds; ``core_registry.rfqs``
#: maps a principal onto one of exactly this many.
LOCK_STRIPES = 1024


def upgrade() -> None:
    op.create_table(
        "rfqs",
        sa.Column("rfq_id", sa.String(64), primary_key=True),
        sa.Column("owner_principal", sa.String(256), nullable=False),
        sa.Column("buyer_reference", sa.String(64), nullable=False, unique=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("respond_by", sa.DateTime(), nullable=False),
        sa.Column("latest_respond_by", sa.DateTime(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("taken_down_at", sa.DateTime(), nullable=True),
        sa.Column("replacement_rfq_id", sa.String(64), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_rfqs_owner_principal", "rfqs", ["owner_principal", "created_at"])
    op.create_index("idx_rfqs_created_at", "rfqs", ["created_at", "rfq_id"])
    stripes = op.create_table(
        "rfq_principal_locks",
        sa.Column("stripe", sa.Integer(), primary_key=True, autoincrement=False),
    )
    op.bulk_insert(stripes, [{"stripe": stripe} for stripe in range(LOCK_STRIPES)])
    op.create_table(
        "rfq_responses",
        sa.Column("response_id", sa.String(64), primary_key=True),
        sa.Column(
            "rfq_id",
            sa.String(64),
            sa.ForeignKey("rfqs.rfq_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("respondent_principal", sa.String(256), nullable=False),
        sa.Column("respondent_reference", sa.String(64), nullable=False, unique=True),
        sa.Column("node_count", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("introduction_id", sa.String(64), nullable=True),
        sa.Column("settled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("idx_rfq_responses_rfq_id", "rfq_responses", ["rfq_id", "created_at"])
    op.create_index(
        "idx_rfq_responses_respondent", "rfq_responses", ["respondent_principal", "created_at"]
    )
    op.create_index(
        "ux_rfq_responses_one_pending",
        "rfq_responses",
        ["rfq_id", "respondent_principal"],
        unique=True,
        sqlite_where=sa.text("state = 'pending'"),
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.create_table(
        "rfq_write_records",
        sa.Column(
            "rfq_id",
            sa.String(64),
            sa.ForeignKey("rfqs.rfq_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("request", sa.JSON(), nullable=False),
    )
    op.create_table(
        "rfq_consent_records",
        sa.Column(
            "response_id",
            sa.String(64),
            sa.ForeignKey("rfq_responses.response_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("principal", sa.String(256), nullable=False),
        sa.Column("account_issuer", sa.String(512), nullable=True),
        sa.Column("account_subject", sa.String(512), nullable=True),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("signed_at", sa.Integer(), nullable=False),
        sa.Column("counterparty", sa.String(64), nullable=False),
        sa.Column("disclosed", sa.JSON(), nullable=False),
        sa.Column("consent", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    # Dropping these tables would discard every RFQ, response and record, which
    # nothing else holds.
    raise NotImplementedError("the RFQ schema is not downgraded; restore a backup instead")
