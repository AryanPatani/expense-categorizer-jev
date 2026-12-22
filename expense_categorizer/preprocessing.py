"""Input cleaning. Deliberately minimal: the text sent to the model must match what was evaluated."""
from __future__ import annotations

import math


class InvalidInput(ValueError):
    """The note or amount is not acceptable. The API turns this into a 422."""

    def __init__(self, message: str, field: str = "label") -> None:
        super().__init__(message)
        self.field = field


def clean_note(text: object, max_length: int) -> str:
    """Trim and collapse repeated whitespace. Case and wording are left untouched."""
    if not isinstance(text, str):
        raise InvalidInput("note must be text")
    cleaned = " ".join(text.split())
    if not cleaned:
        raise InvalidInput("note must not be empty")
    if len(cleaned) > max_length:
        raise InvalidInput(f"note is too long ({len(cleaned)} characters; maximum {max_length})")
    return cleaned


def clean_amount(value: object) -> int | float | None:
    """None or NaN means 'no amount'. Whole numbers stay ints (450, not 450.0), as in the original runs."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InvalidInput("amount must be a number", field="amount") from None
    if math.isnan(number):
        return None
    if math.isinf(number) or number < 0:
        raise InvalidInput("amount must be a finite number that is not negative", field="amount")
    return int(number) if number.is_integer() else number


def normalize_for_cache(text: str) -> str:
    """Lowercased, whitespace-collapsed form. Used later as part of the cache key (Week 4)."""
    return " ".join(text.lower().split())
