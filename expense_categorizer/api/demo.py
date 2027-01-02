"""Public demo endpoints: frozen synthetic answers, stateless and keyless.

These routes never touch the repository, the database, or the budget. Recorded
notes get answers; anything else gets HTTP 200 with a message and samples.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile

from ..categorizer.base import UnrecordedNote
from ..preprocessing import InvalidInput
from ..schemas import DemoBatchResult, DemoBatchSummary, DemoResult, ExpenseCreate, RejectedRow
from .limits import require_demo_limit
from .routes import read_upload_rows

router = APIRouter(dependencies=[Depends(require_demo_limit)])

DEMO_BATCH_MAX_ROWS = 40
UNRECORDED_MESSAGE = (
    "This note is not in the demo set of 87 synthetic notes. Try one of the samples below."
)


def _hit(c) -> DemoResult:
    return DemoResult(
        label=c.label, amount=c.amount, predicted_category=c.output.category,
        confidence=c.output.confidence, probabilities=c.output.probabilities,
        status=c.status,
    )


def _miss(label: str, amount, service) -> DemoResult:
    return DemoResult(label=label, amount=amount, message=UNRECORDED_MESSAGE,
                      samples=service.categorizer.samples())


@router.post("/demo/categorize", response_model=DemoResult, tags=["demo"])
def demo_categorize(body: ExpenseCreate, request: Request):
    """Categorize one note against the frozen demo set. Nothing is stored."""
    service = request.app.state.demo
    try:
        return _hit(service.categorize(body.label, body.amount))
    except UnrecordedNote:
        return _miss(body.label, body.amount, service)


@router.post("/demo/batch", response_model=DemoBatchResult, tags=["demo"])
def demo_batch(request: Request, file: UploadFile = File(...)):
    """Categorize a CSV against the frozen demo set. Unrecorded rows are reported
    per row with samples; the file as a whole never fails for them."""
    service = request.app.state.demo
    label_col, amount_col, rows = read_upload_rows(
        request.app.state.settings, file, DEMO_BATCH_MAX_ROWS)

    results, rejected = [], []
    for line_no, row in enumerate(rows, start=2):  # line 1 is the header
        try:
            amount_text = (row.get(amount_col) or "").strip() if amount_col else ""
            amount = float(amount_text) if amount_text else None
            try:
                results.append(_hit(service.categorize(row.get(label_col), amount)))
            except UnrecordedNote:
                results.append(_miss((row.get(label_col) or "").strip(), amount, service))
        except (InvalidInput, ValueError) as exc:
            rejected.append(RejectedRow(row=line_no, reason=str(exc)))

    answered = sum(r.message is None for r in results)
    summary = DemoBatchSummary(
        total_rows=len(rows), answered=answered,
        unrecorded=len(results) - answered, rejected=len(rejected),
    )
    return DemoBatchResult(summary=summary, results=results, rejected=rejected)
