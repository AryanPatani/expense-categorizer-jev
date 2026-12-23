"""Unit tests for both categorizers. The Jev tests use a stub client and patched
question classes, so they never touch the network, spend credits, or need an API key."""
from types import SimpleNamespace

import pytest

from expense_categorizer.categorizer.base import CategorizerError
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.categorizer.jev import JevCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.definitions import CATEGORY_NAMES, get_definitions
from expense_categorizer.factory import build_categorizer


# --- FakeCategorizer ---


def test_fake_keyword_match_is_confident():
    out = FakeCategorizer().categorize("uber trip", 320)
    assert out.category == "transport"
    assert out.confidence == 0.92
    assert out.source == "fake"
    assert out.recurring is None


def test_fake_no_match_is_unsure():
    out = FakeCategorizer().categorize("mystery thing", 90)
    assert out.category == "other"
    assert out.confidence == 0.40


@pytest.mark.parametrize("note", ["uber trip", "mystery thing"])
def test_fake_probabilities_sum_to_one(note):
    out = FakeCategorizer().categorize(note)
    assert sum(out.probabilities.values()) == pytest.approx(1.0)
    assert set(out.probabilities) == set(CATEGORY_NAMES)


# --- JevCategorizer with a stub client ---


class StubClient:
    """Records each call and replays a canned response (or raises a canned error)."""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def system_one(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


@pytest.fixture
def patched_questions(monkeypatch):
    """Replace the SDK question classes with recorders (restored after each test)."""

    class FakeQuestion:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeChoice(FakeQuestion):
        pass

    class FakeNoul(FakeQuestion):
        pass

    monkeypatch.setattr("typesafe_sdk.Choice", FakeChoice)
    monkeypatch.setattr("typesafe_sdk.Noul", FakeNoul)


def _response(choice="food", confidence=0.95, with_usage=True):
    rest = (1.0 - confidence) / (len(CATEGORY_NAMES) - 1)
    probs = {name: (confidence if name == choice else rest) for name in CATEGORY_NAMES}
    response = SimpleNamespace(
        answers={
            "category": SimpleNamespace(choice=choice, confidence=confidence, probabilities=probs),
            "recurring": SimpleNamespace(noul=0.12),
        }
    )
    if with_usage:
        response.usage = SimpleNamespace(input_tokens=660, output_tokens=0)
    return response


def _jev_categorizer(stub):
    definitions = get_definitions("v2")
    return JevCategorizer(model="jev-test", definitions=definitions, definitions_version="v2", client=stub)


def test_jev_maps_response_to_model_output(patched_questions):
    stub = StubClient(response=_response())
    out = _jev_categorizer(stub).categorize("swiggy order", 450)
    assert out.category == "food"
    assert out.confidence == 0.95
    assert out.probabilities["food"] == 0.95
    assert out.recurring == 0.12
    assert out.source == "jev"
    assert out.input_tokens == 660
    assert out.output_tokens == 0


def test_jev_state_keeps_whole_number_amount_as_int(patched_questions):
    stub = StubClient(response=_response())
    _jev_categorizer(stub).categorize("note", 450)
    state = stub.calls[0]["state"]
    assert state == {"transaction_description": "note", "amount": 450}
    assert isinstance(state["amount"], int)


def test_jev_state_omits_amount_when_none(patched_questions):
    stub = StubClient(response=_response())
    _jev_categorizer(stub).categorize("note")
    assert stub.calls[0]["state"] == {"transaction_description": "note"}


def test_jev_sends_definitions_as_criteria(patched_questions):
    stub = StubClient(response=_response())
    _jev_categorizer(stub).categorize("note", 10)
    questions = stub.calls[0]["questions"]
    assert set(questions) == {"category", "recurring"}
    assert questions["category"].kwargs["criteria"] == get_definitions("v2")
    assert "recurring" in questions["recurring"].kwargs["instructions"].lower()


def test_jev_tolerates_missing_usage(patched_questions):
    stub = StubClient(response=_response(with_usage=False))
    out = _jev_categorizer(stub).categorize("note")
    assert out.input_tokens is None
    assert out.output_tokens is None


def test_jev_wraps_sdk_errors_without_leaking(patched_questions):
    stub = StubClient(error=RuntimeError("secret-boom-123"))
    with pytest.raises(CategorizerError) as exc_info:
        _jev_categorizer(stub).categorize("note")
    assert str(exc_info.value) == "The categorization model request failed."
    assert "secret-boom-123" not in str(exc_info.value)


def test_jev_without_client_and_key_raises_safe_error(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)  # ignore any real key in this terminal
    categorizer = JevCategorizer(model="jev-test", definitions=get_definitions("v2"))
    with pytest.raises(CategorizerError, match="TYPESAFE_API_KEY"):
        categorizer.categorize("note")


def test_build_categorizer_jev_branch_is_lazy():
    categorizer = build_categorizer(Settings(categorizer_mode="jev"))
    assert isinstance(categorizer, JevCategorizer)
    assert "jev" in categorizer.describe()
