"""Unit tests for the categorization pipeline (clean -> model -> route)."""
import pytest

from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.preprocessing import InvalidInput
from expense_categorizer.service import CategorizationService


def _service(threshold=0.8):
    return CategorizationService(FakeCategorizer(), threshold=threshold, max_note_length=200)


def test_pipeline_cleans_input_and_routes_confident_to_auto():
    result = _service().categorize("  uber trip ", 320)
    assert result.label == "uber trip"
    assert result.amount == 320
    assert result.output.category == "transport"
    assert result.status == "auto"
    assert result.final_category == "transport"


def test_pipeline_routes_uncertain_to_review():
    result = _service().categorize("mystery thing", 90)
    assert result.status == "needs_review"
    assert result.final_category == "needs_review"
    assert result.amount == 90


def test_pipeline_amount_defaults_to_none():
    assert _service().categorize("mystery thing").amount is None


@pytest.mark.parametrize("threshold, expected", [(0.3, "auto"), (0.8, "needs_review")])
def test_threshold_decides_routing(threshold, expected):
    # The fake model answers "mystery thing" with confidence 0.40.
    assert _service(threshold).categorize("mystery thing").status == expected


def test_pipeline_rejects_invalid_input():
    with pytest.raises(InvalidInput):
        _service().categorize("   ")
