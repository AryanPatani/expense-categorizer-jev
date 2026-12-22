"""The pipeline: clean the input, ask the categorizer, route by confidence."""
from __future__ import annotations

from dataclasses import dataclass

from .categorizer.base import Categorizer
from .preprocessing import clean_amount, clean_note
from .routing import RoutingStatus, route
from .schemas import ModelOutput


@dataclass(frozen=True)
class Categorization:
    label: str                 # cleaned note
    amount: int | float | None
    output: ModelOutput
    status: RoutingStatus

    @property
    def final_category(self) -> str:
        return self.output.category if self.status == "auto" else "needs_review"


class CategorizationService:
    def __init__(self, categorizer: Categorizer, threshold: float, max_note_length: int) -> None:
        self.categorizer = categorizer
        self.threshold = threshold
        self.max_note_length = max_note_length

    def categorize(self, label: object, amount: object = None) -> Categorization:
        note = clean_note(label, self.max_note_length)
        amt = clean_amount(amount)
        output = self.categorizer.categorize(note, amt)
        return Categorization(note, amt, output, route(output.confidence, self.threshold))
