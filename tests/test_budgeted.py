"""Budgeted live calls: every Jev call reserves first, denials never touch the model.

Database tests need expenses_test migrated to 0002. The stub below pretends to
be the Jev SDK, so nothing here makes a live call or needs a real key.
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.base import BudgetExhausted
from expense_categorizer.categorizer.budgeted import BudgetedCategorizer
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.categorizer.jev import JevCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.definitions import get_definitions
from expense_categorizer.factory import build_service
from expense_categorizer.repository import InMemoryExpenseRepository
from expense_categorizer.schemas import ModelOutput

UTC = timezone.utc


def _reset(session_factory, total_used=0, day=None, day_used=0):
    with session_factory.begin() as session:
        session.execute(
            text("UPDATE live_budget SET total_used = :t, day = :d, day_used = :u WHERE id = 1"),
            {"t": total_used, "d": day, "u": day_used},
        )


def _read(session_factory):
    with session_factory() as session:
        return session.execute(text("SELECT total_used, day, day_used FROM live_budget WHERE id = 1")).one()


class CountingCategorizer:
    """Free inner model that counts how often it was actually called."""

    source = "fake"

    def __init__(self):
        self.calls = 0

    def categorize(self, note, amount=None):
        self.calls += 1
        return ModelOutput(category="food", confidence=0.9, probabilities={"food": 0.9}, source="fake")

    def describe(self):
        return "counting fake"


class StubJevClient:
    """Pretends to be TypeSafeClient.system_one: counts calls, never networks."""

    def __init__(self):
        self.calls = 0

    def system_one(self, **kwargs):
        from types import SimpleNamespace

        self.calls += 1
        return SimpleNamespace(
            answers={
                "category": SimpleNamespace(choice="food", confidence=0.9, probabilities={"food": 0.9}),
                "recurring": SimpleNamespace(noul=0.0),
            }
        )


def _jev_with_stub():
    stub = StubJevClient()
    jev = JevCategorizer(
        model="jev-test",
        definitions=get_definitions("v2"),
        definitions_version="v2",
        client=stub,
    )
    return jev, stub


def _live_client(test_db_url, total_cap=24000, daily_cap=2400):
    """App whose service went through the factory path: real Jev + stub client, wrapped."""
    jev, stub = _jev_with_stub()
    settings = Settings(categorizer_mode="jev", database_url=test_db_url,
                        live_total_cap=total_cap, live_daily_cap=daily_cap,
                        api_key="test-key-123")
    app = create_app(settings=settings, categorizer=jev, repo=InMemoryExpenseRepository())
    return TestClient(app, headers={"X-API-Key": "test-key-123"}), stub


def test_wrapper_delegates_and_exposes_inner(session_factory, db_session):
    _reset(session_factory)
    inner = CountingCategorizer()
    cat = BudgetedCategorizer(inner, session_factory, 24000, 2400)
    out = cat.categorize("uber trip", 320)
    assert out.category == "food"
    assert inner.calls == 1
    assert cat.source == "fake"
    assert cat.describe() == "counting fake"
    assert _read(session_factory) == (1, datetime.now(UTC).date(), 1)


def test_wrapper_denies_at_cap(session_factory, db_session):
    today = datetime.now(UTC).date()
    _reset(session_factory, total_used=0, day=today, day_used=2400)
    inner = CountingCategorizer()
    cat = BudgetedCategorizer(inner, session_factory, 24000, 2400)
    with pytest.raises(BudgetExhausted):
        cat.categorize("uber trip", 320)
    assert inner.calls == 0  # denied before the model was touched
    assert _read(session_factory) == (0, today, 2400)


def test_wrapper_denies_without_database():
    inner = CountingCategorizer()
    cat = BudgetedCategorizer(inner, None, 24000, 2400)
    with pytest.raises(BudgetExhausted):
        cat.categorize("uber trip", 320)
    assert inner.calls == 0


def test_factory_leaves_fake_unwrapped(session_factory, db_session):
    _reset(session_factory)
    service = build_service(Settings(), FakeCategorizer())
    assert isinstance(service.categorizer, FakeCategorizer)
    service.categorize("uber trip", 320)
    assert _read(session_factory) == (0, None, 0)  # free calls spend nothing


def test_denied_service_needs_no_key(session_factory, db_session, test_db_url, monkeypatch):
    today = datetime.now(UTC).date()
    _reset(session_factory, total_used=0, day=today, day_used=2400)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    service = build_service(Settings(categorizer_mode="jev", database_url=test_db_url))
    with pytest.raises(BudgetExhausted):  # not a key error: reservation comes first
        service.categorize("uber trip", 320)


def test_api_single_allowed_then_denied(session_factory, db_session, test_db_url):
    today = datetime.now(UTC).date()
    _reset(session_factory, total_used=0, day=today, day_used=2399)
    client, stub = _live_client(test_db_url)
    resp = client.post("/expenses", json={"label": "uber trip", "amount": 320})
    assert resp.status_code == 201
    assert resp.json()["source"] == "jev"
    assert stub.calls == 1
    resp = client.post("/expenses", json={"label": "ola ride", "amount": 100})
    assert resp.status_code == 503
    assert resp.json() == {"detail": "The live budget is used up, so live answers are unavailable."}
    assert stub.calls == 1  # the denied call never reached the model


def test_batch_half_spend(session_factory, db_session, test_db_url):
    today = datetime.now(UTC).date()
    _reset(session_factory, total_used=0, day=today, day_used=0)
    client, stub = _live_client(test_db_url, total_cap=2, daily_cap=2)
    csv_text = "description,amount\nuber trip,320\nola ride,100\nmetro card,500\n"
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 503
    assert stub.calls == 2  # first two rows billed, third denied
    assert _read(session_factory) == (2, today, 2)
    assert client.get("/expenses").json()["total"] == 0  # ...and nothing stored
