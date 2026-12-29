"""live budget counter (single row)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-26
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    budget = op.create_table(
        "live_budget",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("total_used", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("day", sa.Date(), nullable=True),  # UTC day of day_used; NULL = never used
        sa.Column("day_used", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_live_budget_single_row"),
    )
    op.bulk_insert(budget, [{"id": 1, "total_used": 0, "day": None, "day_used": 0}])


def downgrade() -> None:
    op.drop_table("live_budget")
