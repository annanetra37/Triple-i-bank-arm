"""Workshop mode on the engagement: changes during the workshop are tagged (US-13.3).

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("engagements", sa.Column("workshop_mode", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("engagements", "workshop_mode")
