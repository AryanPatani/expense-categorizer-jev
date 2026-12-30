"""Replays a recording behind the Categorizer interface. No network, no key, no cost."""
from __future__ import annotations

import json
from pathlib import Path

from ..preprocessing import clean_amount, clean_note
from ..schemas import ModelOutput
from .base import UnrecordedNote


class RecordedCategorizer:
    """Looks up frozen Jev outputs by (cleaned note, amount)."""

    source = "recorded"

    def __init__(self, recording_path: str | Path, max_note_length: int = 200) -> None:
        doc = json.loads(Path(recording_path).read_text(encoding="utf-8"))
        self.recording = doc
        self._max_note_length = max_note_length
        self._index = {}
        for item in doc["items"]:
            key = (item["note"], self._amount_key(item["amount"]))
            if key in self._index:
                raise ValueError(f"Recording has a duplicate entry for {item['note']!r}.")
            self._index[key] = item

    @staticmethod
    def _amount_key(amount):
        if amount is None:
            return None
        number = float(amount)
        return int(number) if number.is_integer() else number

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput:
        cleaned = clean_note(note, self._max_note_length)
        key = (cleaned, self._amount_key(clean_amount(amount)))
        try:
            item = self._index[key]
        except KeyError:
            raise UnrecordedNote(f"This note was not recorded: {cleaned[:60]!r}.") from None
        return ModelOutput(
            category=item["category"],
            confidence=item["confidence"],
            probabilities=dict(item["probabilities"]),
            recurring=item["recurring"],
            source="jev",  # these ARE frozen Jev outputs; the class source says "recorded"
            input_tokens=item.get("input_tokens"),
            output_tokens=item.get("output_tokens"),
        )

    def samples(self, n: int = 10) -> list[dict]:
        """First n recorded notes as {"note", "amount"} dicts, for demo suggestions."""
        return [{"note": item["note"], "amount": item["amount"]} for item in self.recording["items"][:max(n, 0)]]

    def describe(self) -> str:
        doc = self.recording
        return (f"recorded | model {doc.get('model', '?')} "
                f"| definitions {doc.get('definitions_version', '?')} "
                f"| {len(doc.get('items', []))} notes")
