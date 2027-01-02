"""Reporting endpoints. They need PostgreSQL (the queries use date_trunc and window functions)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import reports
from ..schemas import MonthlyTotal, ReviewShare, TopCategory
from .auth import require_api_key

router = APIRouter(prefix="/reports", tags=["reports"],
                       dependencies=[Depends(require_api_key)])  # reports need X-API-Key


def _session(request: Request):
    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(501, "Reports need a database: set DATABASE_URL.")
    return factory()


@router.get("/monthly-totals", response_model=list[MonthlyTotal])
def monthly_totals(request: Request, year: int | None = Query(None, ge=2000, le=2100)):
    """Total spend per month and category (GROUP BY)."""
    with _session(request) as session:
        return reports.monthly_totals(session, year)


@router.get("/review-share", response_model=ReviewShare)
def review_share(request: Request):
    """Share of expenses routed to manual review, plus how often people corrected the model (aggregate)."""
    with _session(request) as session:
        return reports.review_share(session)


@router.get("/top-categories", response_model=list[TopCategory])
def top_categories(request: Request, top_n: int = Query(3, ge=1, le=9)):
    """Top categories by spend in each month, ranked with a window function."""
    with _session(request) as session:
        return reports.top_categories(session, top_n)
