"""Unit tests for input cleaning. No model, no database, no network."""
import pytest

from expense_categorizer.preprocessing import (
    InvalidInput,
    clean_amount,
    clean_note,
    normalize_for_cache,
)


def test_clean_note_trims_and_collapses_whitespace():
    assert clean_note("  uber   trip  ", 200) == "uber trip"


def test_clean_note_keeps_case_and_wording():
    assert clean_note("SWIGGY ORDER 4521", 200) == "SWIGGY ORDER 4521"


def test_clean_note_rejects_empty():
    with pytest.raises(InvalidInput):
        clean_note("   ", 200)


def test_clean_note_rejects_too_long():
    with pytest.raises(InvalidInput):
        clean_note("x" * 201, 200)


def test_clean_note_accepts_exactly_max_length():
    assert clean_note("x" * 200, 200) == "x" * 200


@pytest.mark.parametrize("bad", [None, 123, 45.6, ["uber"]])
def test_clean_note_rejects_non_text(bad):
    with pytest.raises(InvalidInput):
        clean_note(bad, 200)


def test_clean_note_error_names_the_label_field():
    with pytest.raises(InvalidInput) as exc_info:
        clean_note("   ", 200)
    assert exc_info.value.field == "label"


def test_clean_amount_none_stays_none():
    assert clean_amount(None) is None


def test_clean_amount_nan_becomes_none():
    assert clean_amount(float("nan")) is None


def test_clean_amount_whole_number_becomes_int():
    result = clean_amount(450.0)
    assert result == 450
    assert isinstance(result, int)


def test_clean_amount_fraction_stays_float():
    result = clean_amount(20.5)
    assert result == 20.5
    assert isinstance(result, float)


def test_clean_amount_accepts_numeric_text():
    assert clean_amount("320") == 320


@pytest.mark.parametrize("bad", [-5, -0.01, float("inf"), float("-inf")])
def test_clean_amount_rejects_negative_and_infinite(bad):
    with pytest.raises(InvalidInput):
        clean_amount(bad)


@pytest.mark.parametrize("bad", ["abc", "", object()])
def test_clean_amount_rejects_non_numeric(bad):
    with pytest.raises(InvalidInput):
        clean_amount(bad)


def test_clean_amount_error_names_the_amount_field():
    with pytest.raises(InvalidInput) as exc_info:
        clean_amount(-5)
    assert exc_info.value.field == "amount"


@pytest.mark.parametrize("raw, expected", [
    ("  UBER   Trip ", "uber trip"),
    ("SWIGGY", "swiggy"),
    ("", ""),
])
def test_normalize_for_cache(raw, expected):
    assert normalize_for_cache(raw) == expected
