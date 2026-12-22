"""create categories and expenses

Revision ID: 0001
Revises:
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Written out here on purpose: a migration is a snapshot and must not change when application code does.
CATEGORIES = [
    ("food", "Meals and items eaten or drunk on the spot"),
    ("groceries", "Items bought to take home"),
    ("transport", "Cabs, fuel, metro, bus, local trains"),
    ("bills", "Utilities, recharge, rent, insurance"),
    ("shopping", "Physical products that are not food or medicine"),
    ("entertainment", "Movies, streaming, games, events"),
    ("health", "Doctors, pharmacy, gym, tests"),
    ("travel", "Flights, intercity trips, hotels"),
    ("other", "Services, fees and anything that fits nowhere else"),
]


def upgrade() -> None:
    categories = op.create_table(
        "categories",
        sa.Column("name", sa.Text(), primary_key=True),
        sa.Column("description", sa.Text(), nullable=False),
    )
    op.create_table(
        "expenses",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2)),
        sa.Column("predicted_category", sa.Text(), sa.ForeignKey("categories.name"), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("corrected_category", sa.Text(), sa.ForeignKey("categories.name")),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount IS NULL OR amount >= 0", name="ck_expenses_amount_nonneg"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_expenses_confidence_range"),
        sa.CheckConstraint("status IN ('auto', 'needs_review')", name="ck_expenses_status"),
    )
    op.create_index("ix_expenses_created_at", "expenses", ["created_at"])
    op.create_index("ix_expenses_status", "expenses", ["status"])
    op.bulk_insert(categories, [{"name": n, "description": d} for n, d in CATEGORIES])


def downgrade() -> None:
    op.drop_index("ix_expenses_status", table_name="expenses")
    op.drop_index("ix_expenses_created_at", table_name="expenses")
    op.drop_table("expenses")
    op.drop_table("categories")
