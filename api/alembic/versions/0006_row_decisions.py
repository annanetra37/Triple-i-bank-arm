"""Workshop decision per Medium row (US-13.2), used by check Q15.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scoring_rows", sa.Column("decision", sa.String(40), nullable=True))
    op.add_column("scoring_rows", sa.Column("decision_rationale", sa.Text(), nullable=True))
    op.add_column("scoring_rows", sa.Column("decision_maker", sa.String(200), nullable=True))
    op.add_column("scoring_rows", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    for c in ("decided_at", "decision_maker", "decision_rationale", "decision"):
        op.drop_column("scoring_rows", c)
