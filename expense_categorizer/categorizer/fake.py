"""A deterministic stand-in that never calls Jev. For development, demos of the API shape and tests.

It reuses the keyword baseline: a keyword match gives high confidence, no match gives low confidence,
so both routing outcomes (auto and needs_review) can be exercised for free.
"""
from __future__ import annotations

from ..baseline import baseline_match
from ..definitions import CATEGORY_NAMES
from ..schemas import ModelOutput


class FakeCategorizer:
    source = "fake"

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput:
        match = baseline_match(note)
        category, top = (match, 0.92) if match else ("other", 0.40)
        rest = (1 - top) / (len(CATEGORY_NAMES) - 1)
        probs = {name: (top if name == category else rest) for name in CATEGORY_NAMES}
        return ModelOutput(category=category, confidence=top, probabilities=probs, recurring=None, source="fake")

    def describe(self) -> str:
        return "fake | keyword rules, no model calls"
