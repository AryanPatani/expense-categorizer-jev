"""API tests with a fake model and a fresh in-memory store per test.

Settings(...) is built directly, so these tests never read your real .env and
never see your terminal's DATABASE_URL. No Jev calls, no database needed.
"""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.base import CategorizerError
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.repository import InMemoryExpenseRepository


TEST_KEY = "test-key-123"  # dummy key, not a secret; proves the plumbing compares values


@pytest.fixture
def client():
    app = create_app(
        settings=Settings(api_key=TEST_KEY),
        categorizer=FakeCategorizer(),
        repo=InMemoryExpenseRepository(),
    )
    return TestClient(app, headers={"X-API-Key": TEST_KEY})


def _client_with(settings):
    app = create_app(
        settings=replace(settings, api_key=TEST_KEY),
        categorizer=FakeCategorizer(),
        repo=InMemoryExpenseRepository(),
    )
    return TestClient(app, headers={"X-API-Key": TEST_KEY})


def test_create_returns_201_with_cleaned_label(client):
    resp = client.post("/expenses", json={"label": "uber   trip", "amount": 320})
    assert resp.status_code == 201
    body = resp.json()
    assert body["label"] == "uber trip"  # inner whitespace collapsed by clean_note
    assert body["predicted_category"] == "transport"
    assert body["status"] == "auto"
    assert body["effective_category"] == "transport"


@pytest.mark.parametrize("body", [
    {"label": "   ", "amount": 10},  # empty after stripping
    {"amount": 10},  # missing note
])
def test_create_rejects_empty_or_missing_note(client, body):
    assert client.post("/expenses", json=body).status_code == 422


def test_create_rejects_too_long_note(client):
    resp = client.post("/expenses", json={"label": "x" * 201, "amount": 10})
    assert resp.status_code == 422


def test_create_rejects_negative_amount(client):
    resp = client.post("/expenses", json={"label": "uber trip", "amount": -5})
    assert resp.status_code == 422


def test_get_missing_expense_is_404(client):
    resp = client.get("/expenses/999")
    assert resp.status_code == 404
    assert "999" in resp.text


def test_patch_missing_expense_is_404(client):
    resp = client.patch("/expenses/999", json={"corrected_category": "food"})
    assert resp.status_code == 404


def test_patch_rejects_invalid_category(client):
    created = client.post("/expenses", json={"label": "mystery thing"}).json()
    resp = client.patch(f"/expenses/{created['id']}", json={"corrected_category": "nonsense"})
    assert resp.status_code == 422


def test_correction_keeps_status_and_sets_effective_category(client):
    created = client.post("/expenses", json={"label": "mystery thing", "amount": 90}).json()
    assert created["status"] == "needs_review"
    resp = client.patch(f"/expenses/{created['id']}", json={"corrected_category": "food"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "needs_review"  # routing history is never rewritten
    assert body["predicted_category"] == "other"
    assert body["corrected_category"] == "food"
    assert body["effective_category"] == "food"


def test_list_filters_by_status(client):
    client.post("/expenses", json={"label": "uber trip"})
    client.post("/expenses", json={"label": "mystery thing"})
    body = client.get("/expenses", params={"status": "needs_review"}).json()
    assert body["total"] == 1
    assert body["items"][0]["label"] == "mystery thing"


def test_list_filters_by_effective_category(client):
    client.post("/expenses", json={"label": "swiggy order"})  # auto food
    review = client.post("/expenses", json={"label": "mystery thing"}).json()
    client.patch(f"/expenses/{review['id']}", json={"corrected_category": "food"})
    client.post("/expenses", json={"label": "uber trip"})  # auto transport
    body = client.get("/expenses", params={"category": "food"}).json()
    assert body["total"] == 2


def test_list_pagination(client):
    client.post("/expenses", json={"label": "uber trip"})
    client.post("/expenses", json={"label": "swiggy order"})
    client.post("/expenses", json={"label": "ola ride"})
    body = client.get("/expenses", params={"limit": 1, "offset": 1}).json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [2]


def test_list_rejects_limit_zero(client):
    assert client.get("/expenses", params={"limit": 0}).status_code == 422


def test_batch_creates_valid_rows(client):
    csv_text = "description,amount\nuber trip,320\nmystery thing,90\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"] == {"total_rows": 2, "created": 2, "auto": 1, "needs_review": 1, "rejected": 0}


def test_batch_lists_rejected_rows_by_line_number(client):
    csv_text = "description,amount\nuber trip,320\n,10\nmystery x,abc\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"]["created"] == 1
    assert [r["row"] for r in body["rejected"]] == [3, 4]  # line 1 is the header


def test_batch_ignores_true_category_column(client):
    csv_text = "description,amount,true_category\nuber trip,320,health\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 200
    created = resp.json()["created"][0]
    assert created["predicted_category"] == "transport"  # the label won, not true_category


def test_batch_rejects_missing_description_column(client):
    csv_text = "note,amount\nuber trip,320\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 422


def test_batch_rejects_too_many_rows():
    client = _client_with(Settings(max_batch_rows=1))
    csv_text = "description,amount\nuber trip,320\nola ride,100\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 413


def test_batch_rejects_oversized_file():
    client = _client_with(Settings(max_upload_bytes=10))
    csv_text = "description,amount\nuber trip,320\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 413


def test_batch_rejects_bad_encoding(client):
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", b"\xff\xd8\xff", "text/csv")})
    assert resp.status_code == 422


class FailingCategorizer:
    source = "broken"

    def categorize(self, note, amount=None):
        raise CategorizerError("down for maintenance")

    def describe(self):
        return "broken"


def test_model_failure_is_503_with_safe_message():
    app = create_app(
        settings=Settings(api_key=TEST_KEY),
        categorizer=FailingCategorizer(),
        repo=InMemoryExpenseRepository(),
    )
    resp = TestClient(app, headers={"X-API-Key": TEST_KEY}).post("/expenses", json={"label": "uber trip"})
    assert resp.status_code == 503
    assert "down for maintenance" in resp.text


def test_health():
    app = create_app(
        settings=Settings(),
        categorizer=FakeCategorizer(),
        repo=InMemoryExpenseRepository(),
    )
    resp = TestClient(app).get("/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok", "mode": "fake", "definitions": "v2", "confidence_threshold": 0.8,
    }


@pytest.mark.parametrize("path", [
    "/reports/review-share",
    "/reports/monthly-totals",
    "/reports/top-categories",
])
def test_reports_need_a_database(client, path):
    resp = client.get(path)
    assert resp.status_code == 501


def test_batch_rejects_empty_file(client):
    resp = client.post("/expenses/batch", files={"file": ("empty.csv", b"", "text/csv")})
    assert resp.status_code == 422


def test_get_existing_expense(client):
    created = client.post("/expenses", json={"label": "uber trip", "amount": 320}).json()
    resp = client.get(f"/expenses/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["label"] == "uber trip"
