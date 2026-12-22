"""The three reporting queries. Each one is plain SQL concepts written with SQLAlchemy."""
from __future__ import annotations

from sqlalchemy import Numeric, and_, cast, extract, func, literal_column, select
from sqlalchemy.orm import Session

from .db.models import ExpenseRow, effective_category

# created_at is timestamptz; convert to UTC before cutting into months, so results do not depend on server settings
_utc = func.timezone("UTC", ExpenseRow.created_at)
_month = func.date_trunc("month", _utc)


def monthly_totals(session: Session, year: int | None = None) -> list[dict]:
    """GROUP BY month and category: total spend and number of expenses.
    Spend with no trusted category yet is shown as its own 'needs_review' bucket, so totals add up."""
    category = func.coalesce(effective_category(), literal_column("'needs_review'"))
    stmt = (
        select(
            _month.label("month"),
            category.label("category"),
            func.coalesce(func.sum(ExpenseRow.amount), 0).label("total"),
            func.count().label("expenses"),
        )
        .group_by(literal_column("1"), literal_column("2"))
        .order_by(literal_column("1"), literal_column("2"))
    )
    if year is not None:
        stmt = stmt.where(extract("year", _utc) == year)
    return [
        {"month": r.month.date(), "category": r.category, "total": float(r.total), "expenses": r.expenses}
        for r in session.execute(stmt)
    ]


def review_share(session: Session) -> dict:
    """One aggregate query using COUNT(*) FILTER (WHERE ...): how much goes to review, and how often
    people disagree with the model. A correction does not change `status`, so the routing rate stays measurable."""
    stmt = select(
        func.count().label("total"),
        func.count().filter(ExpenseRow.status == "auto").label("auto"),
        func.count().filter(ExpenseRow.status == "needs_review").label("needs_review"),
        func.count().filter(ExpenseRow.corrected_category.is_not(None)).label("corrected"),
        func.count().filter(and_(
            ExpenseRow.status == "auto",
            ExpenseRow.corrected_category.is_not(None),
            ExpenseRow.corrected_category != ExpenseRow.predicted_category,
        )).label("auto_corrected"),
    )
    r = session.execute(stmt).one()
    return {
        "total": r.total, "auto": r.auto, "needs_review": r.needs_review,
        "review_share": (r.needs_review / r.total) if r.total else None,
        "corrected": r.corrected, "auto_corrected": r.auto_corrected,
    }


def top_categories(session: Session, top_n: int = 3) -> list[dict]:
    """Top categories by spend in each month, using window functions:
    RANK() OVER (PARTITION BY month ORDER BY total DESC) and SUM(total) OVER (PARTITION BY month).
    Only categorized spend counts (needs_review is left out)."""
    eff = effective_category()
    monthly = (
        select(_month.label("month"), eff.label("category"), func.sum(ExpenseRow.amount).label("total"))
        .where(eff.is_not(None), ExpenseRow.amount.is_not(None))
        .group_by(literal_column("1"), literal_column("2"))
        .cte("monthly")
    )
    ranked = select(
        monthly.c.month,
        monthly.c.category,
        monthly.c.total,
        func.rank().over(partition_by=monthly.c.month, order_by=monthly.c.total.desc()).label("rank"),
        func.round(
            cast(100 * monthly.c.total, Numeric)
            / func.nullif(cast(func.sum(monthly.c.total).over(partition_by=monthly.c.month), Numeric), 0),
            1,
        ).label("pct_of_month"),
    ).subquery("ranked")
    stmt = (
        select(ranked)
        .where(ranked.c.rank <= top_n)
        .order_by(ranked.c.month.desc(), ranked.c.rank, ranked.c.category)
    )
    return [
        {"month": r.month.date(), "category": r.category, "total": float(r.total), "rank": r.rank,
         "pct_of_month": float(r.pct_of_month) if r.pct_of_month is not None else None}
        for r in session.execute(stmt)
    ]
