"""Demo building blocks (step 1, no HTTP yet): schemas, unrecorded error,
samples, config, demo service. No network, no key, no database: everything
comes from the committed synthetic recording.
"""
import pytest
from fastapi.testclient import TestClient

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.base import CategorizerError, UnrecordedNote
from expense_categorizer.categorizer.budgeted import BudgetedCategorizer
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.categorizer.recorded import RecordedCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.factory import build_demo_service
from expense_categorizer.repository import InMemoryExpenseRepository
from expense_categorizer.schemas import DemoBatchResult, DemoBatchSummary, DemoResult


TEST_KEY = "test-key-123"  # dummy key for the GET /expenses emptiness checks


def _client(settings=None):
    if settings is None:
        settings = Settings(api_key=TEST_KEY)
    app = create_app(
        settings=settings,
        categorizer=FakeCategorizer(),  # stored path; the demo path is built from settings
        repo=InMemoryExpenseRepository(),
    )
    return TestClient(app, headers={"X-API-Key": TEST_KEY})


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


def test_demo_single_hit_stores_nothing():
    client = _client()
    resp = client.post("/demo/categorize", json={"label": "SWIGGY ORDER 4521", "amount": 450})
    assert resp.status_code == 200
    body = resp.json()
    assert body["predicted_category"] == "food"
    assert body["status"] == "auto"
    assert body["mode"] == "demo"
    assert "id" not in body
    assert client.get("/expenses").json()["total"] == 0  # stateless: nothing stored


def test_demo_single_unrecorded():
    client = _client()
    resp = client.post("/demo/categorize", json={"label": "a note nobody recorded xyz", "amount": 1})
    assert resp.status_code == 200
    body = resp.json()
    assert body["predicted_category"] is None
    assert "demo set" in body["message"]
    assert 1 <= len(body["samples"]) <= 10
    assert body["mode"] == "demo"


def test_demo_batch_mixed_rows():
    client = _client()
    csv_text = ("description,amount\n"
                "SWIGGY ORDER 4521,450\n"
                "a note nobody recorded xyz,1\n"
                ",10\n")
    resp = client.post("/demo/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"] == {"total_rows": 3, "answered": 1, "unrecorded": 1, "rejected": 1}
    assert body["results"][0]["predicted_category"] == "food"
    assert body["results"][1]["message"] is not None  # unrecorded inline, not a failure
    assert body["rejected"] == [{"row": 4, "reason": body["rejected"][0]["reason"]}]
    assert "id" not in body["results"][0]
    assert client.get("/expenses").json()["total"] == 0


def test_demo_batch_41_rows_is_413():
    client = _client()
    csv_text = "description,amount\n" + "SWIGGY ORDER 4521,450\n" * 41
    resp = client.post("/demo/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 413


def test_demo_batch_needs_description_column():
    client = _client()
    csv_text = "note,amount\nSWIGGY ORDER 4521,450\n"
    resp = client.post("/demo/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 422  # same shared CSV rules as /expenses/batch


def test_demo_works_in_jev_mode_without_key_or_budget(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    client = _client(Settings(categorizer_mode="jev"))  # no database_url either
    resp = client.post("/demo/categorize", json={"label": "SWIGGY ORDER 4521", "amount": 450})
    assert resp.status_code == 200
    assert resp.json()["predicted_category"] == "food"
