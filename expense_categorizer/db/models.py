"""Database tables. Constraints live in the database too, so bad data is rejected even if the code is wrong."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (BigInteger, CheckConstraint, Date, DateTime, Float, ForeignKey, Identity, Index,
                        Integer, Numeric, Text, case, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CategoryRow(Base):
    """The nine allowed categories. Foreign keys below make the database refuse anything else."""
    __tablename__ = "categories"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)  # short display text, not the model's wording


class ExpenseRow(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    predicted_category: Mapped[str] = mapped_column(Text, ForeignKey("categories.name"), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # routing outcome: auto | needs_review
    corrected_category: Mapped[str | None] = mapped_column(Text, ForeignKey("categories.name"))
    source: Mapped[str] = mapped_column(Text, nullable=False)  # which categorizer produced it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("amount IS NULL OR amount >= 0", name="ck_expenses_amount_nonneg"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_expenses_confidence_range"),
        CheckConstraint("status IN ('auto', 'needs_review')", name="ck_expenses_status"),
        Index("ix_expenses_created_at", "created_at"),
        Index("ix_expenses_status", "status"),
    )


class LiveBudgetRow(Base):
    """One row (id = 1) counting spent live calls: all-time plus the current UTC day."""
    __tablename__ = "live_budget"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    total_used: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    day: Mapped[date | None] = mapped_column(Date)
    day_used: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("id = 1", name="ck_live_budget_single_row"),
    )


def effective_category():
    """SQL for 'the category we trust': the human correction, else the prediction if it was auto-accepted,
    else NULL (still waiting for review)."""
    return func.coalesce(
        ExpenseRow.corrected_category,
        case((ExpenseRow.status == "auto", ExpenseRow.predicted_category), else_=None),
    )
