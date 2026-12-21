"""Value-chain nodes (US-7.1), funding sources (US-6.5), dataset citations (US-6.9),
evidence-gap note on topics (US-8.4).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _common():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("archive_reason", sa.Text(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("engagement_id", sa.Uuid(), sa.ForeignKey("engagements.id"), nullable=False, index=True),
    ]


def upgrade() -> None:
    op.create_table(
        "value_chain_nodes", *_common(),
        sa.Column("code", sa.String(8), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("facts", sa.Text(), nullable=True),
        sa.Column("applicable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("engagement_id", "code"),
    )
    op.create_table(
        "funding_sources", *_common(),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("tag", sa.String(16), nullable=False, server_default="Other"),
        sa.Column("amount", sa.BigInteger(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("allocated_row_id", sa.Uuid(), sa.ForeignKey("scoring_rows.id"), nullable=True),
        sa.UniqueConstraint("engagement_id", "code"),
    )
    op.alter_column("citations", "document_version_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("citations", sa.Column("loan_dataset_id", sa.Uuid(), sa.ForeignKey("loan_datasets.id"), nullable=True))
    op.add_column("citations", sa.Column("dataset_table", sa.String(64), nullable=True))
    op.add_column("citations", sa.Column("dataset_cell", sa.String(200), nullable=True))
    op.add_column("topic_assessments", sa.Column("evidence_gap_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("topic_assessments", "evidence_gap_note")
    op.drop_column("citations", "dataset_cell")
    op.drop_column("citations", "dataset_table")
    op.drop_column("citations", "loan_dataset_id")
    op.alter_column("citations", "document_version_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_table("funding_sources")
    op.drop_table("value_chain_nodes")
