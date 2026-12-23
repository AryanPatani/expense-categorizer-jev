"""Unit tests for the keyword baseline used by evaluate.py."""
from expense_categorizer.baseline import baseline_categorize


def test_baseline_returns_matched_category():
    assert baseline_categorize("uber trip") == "transport"


def test_baseline_returns_other_without_match():
    assert baseline_categorize("mystery thing") == "other"
