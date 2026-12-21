"""Virus scan status on document versions; notification preference.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_versions", sa.Column("scan_status", sa.String(16), nullable=False, server_default="not_scanned"))
    op.add_column("document_versions", sa.Column("scan_detail", sa.Text(), nullable=True))
    op.add_column("document_versions", sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("document_versions", "scanned_at")
    op.drop_column("document_versions", "scan_detail")
    op.drop_column("document_versions", "scan_status")
