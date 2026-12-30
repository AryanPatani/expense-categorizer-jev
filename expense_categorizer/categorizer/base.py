"""The model interface. The rest of the code only knows this, never a specific model."""
from __future__ import annotations

from typing import Protocol

from ..schemas import ModelOutput


class CategorizerError(RuntimeError):
    """The model could not produce an answer. The message must be safe to show to API users."""


class UnrecordedNote(CategorizerError):
    """Note has no frozen answer. Demo endpoints catch this and answer with samples."""


class BudgetExhausted(CategorizerError):
    """No budget left (or no database to check). The demo fallback will catch
    this; until then it maps to 503 like any other model failure."""


class Categorizer(Protocol):
    source: str

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput: ...

    def describe(self) -> str: ...
