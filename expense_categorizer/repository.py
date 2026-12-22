"""Where expenses are stored. In memory for now; Week 2 adds a PostgreSQL version of the same interface."""
from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Protocol

from .schemas import Expense, Status


class ExpenseRepository(Protocol):
    def add(self, *, label: str, amount: float | None, predicted_category: str, confidence: float,
            status: Status, source: str) -> Expense: ...
    def get(self, expense_id: int) -> Expense | None: ...
    def list(self, *, status: str | None, category: str | None, limit: int, offset: int) -> tuple[list[Expense], int]: ...
    def set_correction(self, expense_id: int, category: str) -> Expense | None: ...


class InMemoryExpenseRepository:
    def __init__(self) -> None:
        self._items: dict[int, Expense] = {}
        self._next_id = 1
        self._lock = Lock()

    def add(self, *, label, amount, predicted_category, confidence, status, source) -> Expense:
        with self._lock:
            expense = Expense(
                id=self._next_id, label=label, amount=amount, predicted_category=predicted_category,
                confidence=confidence, status=status, corrected_category=None, source=source,
                created_at=datetime.now(timezone.utc),
            )
            self._items[expense.id] = expense
            self._next_id += 1
            return expense

    def get(self, expense_id: int) -> Expense | None:
        return self._items.get(expense_id)

    def list(self, *, status, category, limit, offset):
        with self._lock:
            rows = sorted(self._items.values(), key=lambda e: e.id)
        if status:
            rows = [e for e in rows if e.status == status]
        if category:
            rows = [e for e in rows if e.effective_category == category]
        return rows[offset: offset + limit], len(rows)

    def set_correction(self, expense_id: int, category: str) -> Expense | None:
        with self._lock:
            current = self._items.get(expense_id)
            if current is None:
                return None
            updated = current.model_copy(update={"corrected_category": category})
            self._items[expense_id] = updated
            return updated
