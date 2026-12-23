"""Unit tests for confidence routing. Pure function, no dependencies."""
import pytest

from expense_categorizer.routing import route


def test_confidence_equal_to_threshold_is_auto():
    assert route(0.8, 0.8) == "auto"


def test_confidence_just_below_threshold_is_needs_review():
    assert route(0.7999, 0.8) == "needs_review"


@pytest.mark.parametrize("confidence, threshold, expected", [
    (0.0, 0.0, "auto"),
    (1.0, 1.0, "auto"),
    (0.95, 0.9, "auto"),
    (0.5, 0.9, "needs_review"),
    (0.0, 0.8, "needs_review"),
    (1.0, 0.8, "auto"),
])
def test_route_across_thresholds(confidence, threshold, expected):
    assert route(confidence, threshold) == expected
