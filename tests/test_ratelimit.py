"""Rate limits: demo per IP, stored POSTs per key plus IP backstop, auth-failure
lockout, and the small live-batch cap. A fake clock moves time, so no test sleeps.
"""
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import text

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.categorizer.jev import JevCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.definitions import get_definitions
from expense_categorizer.ratelimit import RateLimiter
from expense_categorizer.repository import InMemoryExpenseRepository

KEY = "test-key-123"


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def _client(settings, clock):
    app = create_app(settings=settings, categorizer=FakeCategorizer(),
                     repo=InMemoryExpenseRepository(), clock=clock)
    return TestClient(app, headers={"X-API-Key": KEY})


def test_demo_limit_and_recovery():
    clock = FakeClock()
    client = _client(Settings(api_key=KEY, rate_demo_per_min=3), clock)
    for _ in range(3):
        assert client.post("/demo/categorize", json={"label": "x"}).status_code == 200
    resp = client.post("/demo/categorize", json={"label": "x"})
    assert resp.status_code == 429
    assert "Retry-After" in resp.headers
    clock.advance(61)
    assert client.post("/demo/categorize", json={"label": "x"}).status_code == 200


def test_key_limit_and_recovery():
    clock = FakeClock()
    client = _client(Settings(api_key=KEY, rate_key_per_min=3, rate_ip_backstop_per_min=100), clock)
    for _ in range(3):
        assert client.post("/expenses", json={"label": "uber trip"}).status_code == 201
    resp = client.post("/expenses", json={"label": "uber trip"})
    assert resp.status_code == 429
    assert "Retry-After" in resp.headers
    clock.advance(61)
    assert client.post("/expenses", json={"label": "uber trip"}).status_code == 201


def test_ip_backstop():
    clock = FakeClock()
    client = _client(Settings(api_key=KEY, rate_key_per_min=100, rate_ip_backstop_per_min=2), clock)
    for _ in range(2):
        assert client.post("/expenses", json={"label": "uber trip"}).status_code == 201
    assert client.post("/expenses", json={"label": "uber trip"}).status_code == 429


def test_failed_auth_lockout_and_recovery():
    clock = FakeClock()
    app = create_app(
        settings=Settings(api_key=KEY, rate_authfail_per_min=2),
        categorizer=FakeCategorizer(), repo=InMemoryExpenseRepository(), clock=clock)
    keyless = TestClient(app)
    keyed = TestClient(app, headers={"X-API-Key": KEY})  # same app: shares the lockout
    assert keyless.post("/expenses", json={"label": "x"}).status_code == 401
    assert keyless.post("/expenses", json={"label": "x"}).status_code == 401
    assert keyless.post("/expenses", json={"label": "x"}).status_code == 429  # IP locked
    assert keyed.post("/expenses", json={"label": "x"}).status_code == 429  # even the right key waits
    clock.advance(61)
    assert keyed.post("/expenses", json={"label": "x"}).status_code == 201


def test_health_never_limited():
    clock = FakeClock()
    client = _client(Settings(api_key=KEY, rate_demo_per_min=1, rate_key_per_min=1,
                              rate_ip_backstop_per_min=1, rate_authfail_per_min=1), clock)
    for _ in range(10):
        assert client.get("/health").status_code == 200


def test_live_batch_row_cap_uses_no_budget(session_factory, db_session, test_db_url):
    from types import SimpleNamespace

    class StubJevClient:
        def __init__(self):
            self.calls = 0

        def system_one(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(answers={
                "category": SimpleNamespace(choice="food", confidence=0.9,
                                            probabilities={"food": 0.9}),
                "recurring": SimpleNamespace(noul=0.0)})

    today = datetime.now(timezone.utc).date()
    with session_factory.begin() as session:
        session.execute(text("UPDATE live_budget SET total_used = 0, day = :d, day_used = 0 WHERE id = 1"),
                        {"d": today})
    stub = StubJevClient()
    jev = JevCategorizer(model="jev-test", definitions=get_definitions("v2"),
                         definitions_version="v2", client=stub)
    app = create_app(
        settings=Settings(categorizer_mode="jev", database_url=test_db_url, api_key=KEY),
        categorizer=jev, repo=InMemoryExpenseRepository())
    client = TestClient(app, headers={"X-API-Key": KEY})
    csv_text = "description,amount\n" + "SWIGGY ORDER 4521,450\n" * 11
    resp = client.post("/expenses/batch", files={"file": ("batch.csv", csv_text, "text/csv")})
    assert resp.status_code == 413
    assert stub.calls == 0  # rejected before any reservation or call
    with session_factory() as session:
        assert session.execute(text("SELECT total_used, day_used FROM live_budget WHERE id = 1")).one() == (0, 0)


def test_limiter_keys_are_independent_and_pruned():
    clock = FakeClock()
    limiter = RateLimiter(clock)
    assert limiter.allow("a", 1, 60.0) == (True, 0.0)
    assert limiter.allow("a", 1, 60.0)[0] is False
    assert limiter.allow("b", 1, 60.0) == (True, 0.0)  # another key is unaffected
    clock.advance(61)
    assert limiter.allow("a", 1, 60.0) == (True, 0.0)  # old hits expired
