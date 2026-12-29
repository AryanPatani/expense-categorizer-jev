"""Spends one budget reservation per live call; denies when broke or blind."""
from __future__ import annotations

from ..budget import reserve
from ..schemas import ModelOutput
from .base import BudgetExhausted, Categorizer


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

    def describe(self) -> str:
        return self._inner.describe()

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput:
        if self._session_factory is None or not reserve(
            self._session_factory, self._total_cap, self._daily_cap
        ):
            raise BudgetExhausted("The live budget is used up, so live answers are unavailable.")
        return self._inner.categorize(note, amount)
