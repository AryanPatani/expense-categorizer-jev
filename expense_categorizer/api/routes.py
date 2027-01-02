"""HTTP endpoints. Handlers are plain `def` on purpose: FastAPI runs them in a thread pool,
so a slow, blocking model call does not freeze the whole server."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile

from ..preprocessing import InvalidInput
from .auth import require_api_key
from .limits import require_expenses_limit
from ..schemas import (BatchResult, BatchSummary, Category, Expense, ExpenseCorrection, ExpenseCreate,
                       ExpenseList, RejectedRow, Status)

router = APIRouter()  # public routes (/health)

expenses_router = APIRouter(dependencies=[Depends(require_api_key)])  # /expenses* need X-API-Key


def _store_result(request: Request, c):
    return request.app.state.repo.add(
        label=c.label, amount=c.amount, predicted_category=c.output.category,
        confidence=c.output.confidence, status=c.status, source=c.output.source,
    )


@router.get("/health", tags=["meta"])
def health(request: Request):
    s = request.app.state.settings
    return {
        "status": "ok",
        "mode": s.categorizer_mode,
        "definitions": s.definitions_version,
        "confidence_threshold": s.confidence_threshold,
    }


@expenses_router.post("/expenses", response_model=Expense, status_code=201, tags=["expenses"],
                            dependencies=[Depends(require_expenses_limit)])
def create_expense(body: ExpenseCreate, request: Request):
    """Add one expense; it is categorized immediately and routed to auto or needs_review."""
    return _store_result(request, request.app.state.service.categorize(body.label, body.amount))


def read_upload_rows(settings, file: UploadFile, max_rows: int):
    """Read and validate a CSV upload; returns (label_col, amount_col, rows).

    Shared by /expenses/batch and /demo/batch so both enforce identical CSV
    rules; only the row limit differs. Raises the same 422/413 errors for both."""
    raw = file.file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is too large (maximum {settings.max_upload_bytes} bytes).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "File must be a UTF-8 encoded CSV.") from None

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(422, "The CSV file is empty.")
    columns = {name.strip().lower(): name for name in reader.fieldnames if name}
    label_col = columns.get("description") or columns.get("label")
    amount_col = columns.get("amount") or columns.get("amt")
    if label_col is None:
        raise HTTPException(422, "CSV needs a 'description' (or 'label') column.")

    rows = list(reader)
    if len(rows) > max_rows:
        raise HTTPException(413, f"Too many rows ({len(rows)}); maximum is {max_rows}.")
    return label_col, amount_col, rows


@expenses_router.post("/expenses/batch", response_model=BatchResult, tags=["expenses"],
                            dependencies=[Depends(require_expenses_limit)])
def create_batch(request: Request, file: UploadFile = File(...)):
    """Upload a CSV with a `description` (or `label`) column and an optional `amount` column.
    Any `true_category` column is ignored and never sent to the model."""
    settings = request.app.state.settings
    service = request.app.state.service

    label_col, amount_col, rows = read_upload_rows(settings, file, settings.max_batch_rows)

    # Live batches are capped small, before a single reservation is spent.
    if settings.categorizer_mode == "jev" and len(rows) > settings.live_batch_max_rows:
        raise HTTPException(
            413, f"Live mode allows at most {settings.live_batch_max_rows} rows per batch.")

    # Phase 1: categorize everything. If the model fails, nothing has been stored yet.
    categorized, rejected = [], []
    for line_no, row in enumerate(rows, start=2):  # line 1 is the header
        try:
            amount_text = (row.get(amount_col) or "").strip() if amount_col else ""
            amount = float(amount_text) if amount_text else None
            categorized.append(service.categorize(row.get(label_col), amount))
        except (InvalidInput, ValueError) as exc:
            rejected.append(RejectedRow(row=line_no, reason=str(exc)))

    # Phase 2: store.
    created = [_store_result(request, c) for c in categorized]
    summary = BatchSummary(
        total_rows=len(rows), created=len(created),
        auto=sum(e.status == "auto" for e in created),
        needs_review=sum(e.status == "needs_review" for e in created),
        rejected=len(rejected),
    )
    return BatchResult(summary=summary, created=created, rejected=rejected)


@expenses_router.get("/expenses", response_model=ExpenseList, tags=["expenses"])
def list_expenses(
    request: Request,
    status: Status | None = None,
    category: Category | None = Query(None, description="Matches the corrected category, or the prediction if it was trusted."),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    items, total = request.app.state.repo.list(status=status, category=category, limit=limit, offset=offset)
    return ExpenseList(items=items, total=total, limit=limit, offset=offset)


@expenses_router.get("/expenses/{expense_id}", response_model=Expense, tags=["expenses"])
def get_expense(expense_id: int, request: Request):
    expense = request.app.state.repo.get(expense_id)
    if expense is None:
        raise HTTPException(404, f"Expense {expense_id} not found.")
    return expense


@expenses_router.patch("/expenses/{expense_id}", response_model=Expense, tags=["expenses"])
def correct_expense(expense_id: int, body: ExpenseCorrection, request: Request):
    """Correct the category of an expense (for example one that was routed to review)."""
    expense = request.app.state.repo.set_correction(expense_id, body.corrected_category)
    if expense is None:
        raise HTTPException(404, f"Expense {expense_id} not found.")
    return expense
