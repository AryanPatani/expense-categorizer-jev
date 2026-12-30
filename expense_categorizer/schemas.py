"""Pydantic models: what goes into and out of the API, and what a model returns."""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, computed_field

Category = Literal[
    "food", "groceries", "transport", "bills", "shopping",
    "entertainment", "health", "travel", "other",
]
Status = Literal["auto", "needs_review"]  # the routing outcome; a correction never changes it


class ModelOutput(BaseModel):
    """What any categorizer returns. The API never sees SDK objects, only this."""
    category: str
    confidence: float = Field(ge=0, le=1)
    probabilities: dict[str, float]
    recurring: float | None = None
    source: Literal["jev", "fake"]
    input_tokens: int | None = None     # billable input tokens, when the model reports them
    output_tokens: int | None = None


class ExpenseCreate(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    amount: float | None = Field(default=None, ge=0, le=10_000_000)


class ExpenseCorrection(BaseModel):
    corrected_category: Category


class Expense(BaseModel):
    id: int
    label: str
    amount: float | None
    predicted_category: str          # the model's top pick, kept even when routed to review
    confidence: float
    status: Status
    corrected_category: Category | None = None
    source: str
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def effective_category(self) -> str | None:
        """Your correction if there is one; else the prediction if it was trusted; else None."""
        if self.corrected_category:
            return self.corrected_category
        return self.predicted_category if self.status == "auto" else None


class ExpenseList(BaseModel):
    items: list[Expense]
    total: int
    limit: int
    offset: int


class RejectedRow(BaseModel):
    row: int
    reason: str


class BatchSummary(BaseModel):
    total_rows: int
    created: int
    auto: int
    needs_review: int
    rejected: int


class BatchResult(BaseModel):
    summary: BatchSummary
    created: list[Expense]
    rejected: list[RejectedRow]


class DemoSample(BaseModel):
    note: str
    amount: float | None = None


class DemoResult(BaseModel):
    """Stateless demo answer. A recorded hit fills the answer half; an
    unrecorded note fills message + samples and leaves answers None."""
    label: str
    amount: float | None = None
    predicted_category: str | None = None
    confidence: float | None = None
    probabilities: dict[str, float] | None = None
    status: Status | None = None
    message: str | None = None
    samples: list[DemoSample] | None = None
    mode: Literal["demo"] = "demo"


class DemoBatchSummary(BaseModel):
    total_rows: int
    answered: int
    unrecorded: int
    rejected: int


class DemoBatchResult(BaseModel):
    summary: DemoBatchSummary
    results: list[DemoResult]
    rejected: list[RejectedRow]


class MonthlyTotal(BaseModel):
    month: date
    category: str          # "needs_review" holds spend that is not categorized yet
    total: float
    expenses: int


class ReviewShare(BaseModel):
    total: int
    auto: int
    needs_review: int
    review_share: float | None   # needs_review / total, None when there are no expenses
    corrected: int               # expenses a human corrected
    auto_corrected: int          # auto-accepted expenses a human changed to a different category


class TopCategory(BaseModel):
    month: date
    category: str
    total: float
    rank: int
    pct_of_month: float | None
