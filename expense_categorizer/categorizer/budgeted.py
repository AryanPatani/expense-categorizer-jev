"""Spends one budget reservation per live call; denies when broke or blind."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from ..budget import reserve
from ..schemas import ModelOutput
from .base import BudgetExhausted, Categorizer

BUDGET_SPENT_MESSAGE = "The live budget is used up, so live answers are unavailable."

# Prepaid calls left for the current request. A ContextVar is per-thread, so it
# is never shared between threads, and prepaid_calls() resets it afterwards.
_prepaid: ContextVar[int] = ContextVar("budget_prepaid", default=0)


@contextmanager
def prepaid_calls(n: int):
    """Cover the next n BudgetedCategorizer calls in this thread from a bulk
    reservation that was already spent. Always use as `with` so it resets."""
    token = _prepaid.set(_prepaid.get() + n)
    try:
        yield
    finally:
        _prepaid.reset(token)


class BudgetedCategorizer:
    """Wraps a paid categorizer so no call reaches the model without a reservation."""

    def __init__(self, inner: Categorizer, session_factory, total_cap: int, daily_cap: int) -> None:
        self._inner = inner
        self._session_factory = session_factory
        self._total_cap = total_cap
        self._daily_cap = daily_cap

    @property
    def source(self) -> str:
        return self._inner.source

    @property
    def session_factory(self):
        """The database this wrapper reserves from (None = fail closed)."""
        return self._session_factory

    def describe(self) -> str:
        return self._inner.describe()

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput:
        remaining = _prepaid.get()
        if remaining > 0:
            _prepaid.set(remaining - 1)
        elif self._session_factory is None or not reserve(
            self._session_factory, self._total_cap, self._daily_cap
        ):
            raise BudgetExhausted(BUDGET_SPENT_MESSAGE)
        return self._inner.categorize(note, amount)
