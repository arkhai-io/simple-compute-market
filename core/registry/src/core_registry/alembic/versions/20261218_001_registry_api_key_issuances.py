"""Key issuances: an issuance id and the one key it minted.

``api_key_issuances`` binds a caller's issuance id to the key the issuance
minted, or, with no key, records the id withdrawn before it minted. It holds no
secret, hash or copy of the request. Existing keys, the bootstrap key and keys
minted through the manual route among them, have no issuance and need none, so
nothing is backfilled.

Times are UTC instants, as the key table stores them.

Revision ID: 20261218_001_registry_api_key_issuances
Revises: 20261213_001_registry_rfq_search_values
"""

from alembic import op
import sqlalchemy as sa

revision = "20261218_001_registry_api_key_issuances"
down_revision = "20261213_001_registry_rfq_search_values"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_key_issuances",
        sa.Column("issuance_id", sa.String(128), primary_key=True),
        sa.Column("key_id", sa.Integer(), sa.ForeignKey("api_keys.id"), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # Dropping the table would let an issuance id withdrawn with no key mint
    # again, and an older image refuses this schema as ahead, so a rollback
    # restores the backup taken before the upgrade, as every revision after the
    # RFQ schema's does.
    raise NotImplementedError("key issuances are not downgraded; restore the backup taken before the upgrade instead")
