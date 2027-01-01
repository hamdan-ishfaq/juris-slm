"""Document ingest claim, lease and attempt count, so a crashed worker can't leave a document stuck.

Revision ID: 023_ingest_claim
Revises: 022_law_graph
"""
from alembic import op
import sqlalchemy as sa

revision = "023_ingest_claim"
down_revision = "022_law_graph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matter_documents", sa.Column("ingest_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("matter_documents", sa.Column("ingest_claim", sa.Uuid(), nullable=True))
    op.add_column("matter_documents", sa.Column("ingest_lease_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("matter_documents", sa.Column("ingest_queued_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("matter_documents", "ingest_queued_at")
    op.drop_column("matter_documents", "ingest_lease_until")
    op.drop_column("matter_documents", "ingest_claim")
    op.drop_column("matter_documents", "ingest_attempts")
