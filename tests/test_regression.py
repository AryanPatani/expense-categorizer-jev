"""Regression test on FROZEN model outputs for synthetic notes.

This replays recorded outputs to check MY code and routing logic. It is NOT a
measure of the live model's accuracy: 100% here reflects that these notes are
synthetic and easy, not model quality. No network, no key, no cost.
"""
import json
from pathlib import Path

import pytest

from expense_categorizer.categorizer.recorded import RecordedCategorizer
from expense_categorizer.service import CategorizationService

RECORDING = Path(__file__).resolve().parent.parent / "recordings" / "synthetic_v2.json"

# Frozen values for this exact recording (v2, threshold 0.8, 87 notes).
# If you deliberately re-record (new model or definitions), update these
# constants in the SAME commit as the new recording.
EXPECTED_TOTAL = 87
EXPECTED_CORRECT = 87
EXPECTED_REVIEW_COUNT = 3
ACCURACY_BACKSTOP = 0.95


def _load():
    return json.loads(RECORDING.read_text(encoding="utf-8"))


def _service(threshold):
    return CategorizationService(
        RecordedCategorizer(RECORDING), threshold=threshold, max_note_length=200
    )


def test_frozen_accuracy_and_review_count():
    doc = _load()
    items = doc["items"]
    assert len(items) == EXPECTED_TOTAL
    service = _service(doc["threshold"])
    correct, review = 0, 0
    for item in items:
        result = service.categorize(item["note"], item["amount"])
        if result.output.category == item["true_category"]:
            correct += 1
        if result.status == "needs_review":
            review += 1
    assert correct == EXPECTED_CORRECT
    assert review == EXPECTED_REVIEW_COUNT


def test_accuracy_backstop():
    items = _load()["items"]
    correct = sum(1 for i in items if i["category"] == i["true_category"])
    assert correct / len(items) >= ACCURACY_BACKSTOP


@pytest.mark.parametrize("threshold", [0.5, 0.8, 0.9, 0.95, 1.0])
def test_routing_matches_independent_count(threshold):
    items = _load()["items"]
    expected = sum(1 for i in items if i["confidence"] < threshold)  # plain JSON, no app code
    service = _service(threshold)
    got = sum(
        1 for i in items
        if service.categorize(i["note"], i["amount"]).status == "needs_review"
    )
    assert got == expected


def test_confidence_equal_to_threshold_is_auto(tmp_path):
    doc = _load()
    doc["items"] = [{
        "note": "edge note", "amount": 10, "true_category": "food",
        "category": "food", "confidence": 0.8,
        "probabilities": {"food": 0.8}, "recurring": None,
        "input_tokens": None, "output_tokens": None,
    }]
    path = tmp_path / "edge.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    service = CategorizationService(
        RecordedCategorizer(path), threshold=0.8, max_note_length=200
    )
    assert service.categorize("edge note", 10).status == "auto"
