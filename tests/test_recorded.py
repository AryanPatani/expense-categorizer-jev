"""Unit tests for the recording replay. Uses a tiny hand-made recording, no network."""
import json

import pytest

from expense_categorizer.categorizer.base import CategorizerError
from expense_categorizer.categorizer.recorded import RecordedCategorizer


@pytest.fixture
def recording_path(tmp_path):
    doc = {
        "model": "jev-test", "definitions_version": "v2", "threshold": 0.8,
        "source_files": [], "recorded_at": "2026-01-01T00:00:00+00:00",
        "total_calls": 2, "total_input_tokens": 1320,
        "items": [
            {"note": "uber trip", "amount": 320, "true_category": "transport",
             "category": "transport", "confidence": 0.92,
             "probabilities": {"transport": 0.92, "other": 0.01}, "recurring": 0.05,
             "input_tokens": 660, "output_tokens": 0},
            {"note": "mystery thing", "amount": None, "true_category": "other",
             "category": "other", "confidence": 0.4,
             "probabilities": {"other": 0.4, "food": 0.1}, "recurring": None,
             "input_tokens": None, "output_tokens": None},
        ],
    }
    path = tmp_path / "mini.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_replays_exact_output(recording_path):
    out = RecordedCategorizer(recording_path).categorize("uber trip", 320)
    assert (out.category, out.confidence, out.recurring) == ("transport", 0.92, 0.05)
    assert out.probabilities["transport"] == 0.92
    assert out.input_tokens == 660


def test_amount_int_and_float_match(recording_path):
    cat = RecordedCategorizer(recording_path)
    assert cat.categorize("uber trip", 320.0).category == "transport"


def test_whitespace_variants_match(recording_path):
    cat = RecordedCategorizer(recording_path)
    assert cat.categorize("  uber   trip ", 320).category == "transport"


def test_missing_note_is_clear_error(recording_path):
    with pytest.raises(CategorizerError, match="not recorded"):
        RecordedCategorizer(recording_path).categorize("never seen", 1)
