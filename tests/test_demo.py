"""Demo building blocks (step 1, no HTTP yet): schemas, unrecorded error,
samples, config, demo service. No network, no key, no database: everything
comes from the committed synthetic recording.
"""
import pytest

from expense_categorizer.categorizer.base import CategorizerError, UnrecordedNote
from expense_categorizer.categorizer.budgeted import BudgetedCategorizer
from expense_categorizer.categorizer.recorded import RecordedCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.factory import build_demo_service
from expense_categorizer.schemas import DemoBatchResult, DemoBatchSummary, DemoResult


def test_samples_returns_ten_recorded_notes():
    cat = build_demo_service(Settings()).categorizer
    samples = cat.samples()
    assert len(samples) == 10
    assert all(set(s) == {"note", "amount"} and s["note"].strip() for s in samples)
    assert len(cat.samples(3)) == 3
    assert cat.samples(0) == []


def test_unrecorded_raises_specific_error():
    service = build_demo_service(Settings())
    with pytest.raises(UnrecordedNote):
        service.categorize("a note nobody recorded xyz", 1)
    # ...and it is still a CategorizerError, so old handlers keep working.
    with pytest.raises(CategorizerError):
        service.categorize("a note nobody recorded xyz", 1)


def test_recorded_hit_matches_whitespace_and_amount_forms():
    service = build_demo_service(Settings())
    plain = service.categorize("SWIGGY ORDER 4521", 450)
    assert (plain.output.category, plain.status) == ("food", "auto")
    spaced = service.categorize("  SWIGGY   ORDER 4521 ", 450.0)
    assert (spaced.output.category, spaced.output.confidence) == (
        plain.output.category, plain.output.confidence)


def test_demo_result_schema_hit_and_miss():
    hit = DemoResult(label="SWIGGY ORDER 4521", amount=450, predicted_category="food",
                     confidence=1.0, probabilities={"food": 1.0}, status="auto")
    assert hit.mode == "demo" and hit.message is None and hit.samples is None
    miss = DemoResult(label="mystery xyz", amount=1, message="not in the demo set",
                      samples=[{"note": "SWIGGY ORDER 4521", "amount": 450}])
    assert miss.mode == "demo" and miss.predicted_category is None
    assert miss.samples[0].note == "SWIGGY ORDER 4521"


def test_demo_batch_result_schema():
    result = DemoBatchResult(
        summary=DemoBatchSummary(total_rows=3, answered=1, unrecorded=1, rejected=1),
        results=[DemoResult(label="a", predicted_category="food")],
        rejected=[{"row": 3, "reason": "empty note"}],
    )
    assert result.summary.answered == 1 and result.rejected[0].row == 3


def test_demo_service_spends_nothing():
    service = build_demo_service(Settings())
    assert isinstance(service.categorizer, RecordedCategorizer)
    assert not isinstance(service.categorizer, BudgetedCategorizer)  # nothing to wrap: free path


def test_demo_recording_setting(monkeypatch):
    assert Settings().demo_recording == "recordings/synthetic_v2.json"
    monkeypatch.setenv("DEMO_RECORDING", "custom.json")
    assert Settings.from_env().demo_recording == "custom.json"
